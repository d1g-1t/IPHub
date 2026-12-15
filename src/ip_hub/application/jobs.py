from dataclasses import dataclass
from datetime import date
from uuid import UUID

import structlog
from sqlalchemy import select, update

from ip_hub.application import docket, watch
from ip_hub.application.context import UnitOfWork
from ip_hub.domain import trademarks as tm_rules
from ip_hub.domain.enums import DeadlineStatus, RenewalPhase, TrademarkStatus
from ip_hub.infrastructure.db.models import AuditEvent, Deadline, Organization, Patent, Trademark
from ip_hub.infrastructure.db.session import SessionFactory

log = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class ScanResult:
    expired: int
    overdue: int
    synced: int


async def scan_docket(session_factory: SessionFactory, today: date) -> ScanResult:
    expired = synced = 0
    async with session_factory() as session:
        uow = UnitOfWork(session, lambda: today)
        for mark in await uow.all(select(Trademark).where(Trademark.status == TrademarkStatus.REGISTERED.value)):
            if mark.expiry_date and tm_rules.renewal_window(mark.expiry_date).phase(today) is RenewalPhase.LAPSED:
                mark.status = TrademarkStatus.EXPIRED.value
                session.add(
                    AuditEvent(
                        org_id=mark.org_id,
                        actor_id=None,
                        event_type="trademark.expired",
                        entity_id=mark.id,
                        payload={"expiry": mark.expiry_date.isoformat()},
                    )
                )
                expired += 1
            await docket.sync_trademark(uow, mark)
            synced += 1
        for patent in await uow.all(select(Patent).where(Patent.grant_date.is_not(None))):
            await docket.sync_patent(uow, patent)
            synced += 1
        result = await session.execute(
            update(Deadline)
            .where(Deadline.status == DeadlineStatus.OPEN.value, Deadline.due_on < today)
            .values(status=DeadlineStatus.OVERDUE.value)
        )
        await session.commit()
    outcome = ScanResult(expired, result.rowcount, synced)
    log.info("docket.scanned", expired=outcome.expired, overdue=outcome.overdue, synced=outcome.synced)
    return outcome


async def run_watch(
    session_factory: SessionFactory, today: date, threshold: float, org_id: UUID | None = None
) -> dict[str, int]:
    totals = {"processed": 0, "alerts": 0}
    async with session_factory() as session:
        uow = UnitOfWork(session, lambda: today)
        orgs = [org_id] if org_id else list((await session.execute(select(Organization.id))).scalars())
        for org in orgs:
            processed, alerts = await watch.run_matching(uow, org, threshold)
            totals["processed"] += processed
            totals["alerts"] += alerts
        await session.commit()
    log.info("watch.run", **totals)
    return totals
