from dataclasses import asdict, dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select

from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.domain.enums import AlertSeverity, AlertStatus, FeedSource, TrademarkStatus
from ip_hub.domain.errors import TransitionNotAllowed
from ip_hub.domain.similarity import compare
from ip_hub.infrastructure.db.models import Alert, Trademark, WatchFeedEntry

WATCHED = (TrademarkStatus.FILED.value, TrademarkStatus.REGISTERED.value)


@dataclass(frozen=True, slots=True)
class FeedItem:
    source: FeedSource
    reference: str
    designation: str
    classes: list[int]
    applicant: str | None
    published_on: date


@dataclass(frozen=True, slots=True)
class WatchRun:
    imported: int
    skipped: int
    processed: int
    alerts: int


async def import_feed(uow: UnitOfWork, actor: Actor, items: list[FeedItem]) -> tuple[int, int]:
    imported = skipped = 0
    seen: set[tuple[str, str]] = set()
    for item in items:
        key = (item.source.value, item.reference)
        exists = await uow.session.execute(
            select(WatchFeedEntry.id).where(
                WatchFeedEntry.org_id == actor.org_id,
                WatchFeedEntry.source == item.source.value,
                WatchFeedEntry.reference == item.reference,
            )
        )
        if key in seen or exists.first() is not None:
            skipped += 1
            continue
        seen.add(key)
        uow.session.add(
            WatchFeedEntry(
                org_id=actor.org_id,
                source=item.source.value,
                reference=item.reference,
                designation=item.designation,
                classes=sorted(set(item.classes)),
                applicant=item.applicant,
                published_on=item.published_on,
            )
        )
        imported += 1
    await uow.session.flush()
    await uow.record(actor, "watch.imported", None, {"imported": imported, "skipped": skipped})
    return imported, skipped


async def run_matching(uow: UnitOfWork, org_id: UUID, threshold: float) -> tuple[int, int]:
    marks = await uow.all(select(Trademark).where(Trademark.org_id == org_id, Trademark.status.in_(WATCHED)))
    entries = await uow.all(
        select(WatchFeedEntry).where(WatchFeedEntry.org_id == org_id, WatchFeedEntry.processed.is_(False))
    )
    created = 0
    for entry in entries:
        for mark in marks:
            if entry.reference in (mark.registration_number, mark.application_number):
                continue
            score = compare(
                mark.designation,
                entry.designation,
                frozenset(c["number"] for c in mark.classes),
                frozenset(entry.classes),
            )
            if score.score < threshold:
                continue
            uow.session.add(
                Alert(
                    org_id=org_id,
                    trademark_id=mark.id,
                    entry_id=entry.id,
                    score=asdict(score),
                    severity=score.severity.value,
                    status=AlertStatus.NEW.value,
                )
            )
            created += 1
        entry.processed = True
    await uow.session.flush()
    return len(entries), created


async def list_alerts(
    uow: UnitOfWork, actor: Actor, status: AlertStatus | None, severity: AlertSeverity | None
) -> list[tuple[Alert, WatchFeedEntry]]:
    query = (
        select(Alert, WatchFeedEntry)
        .join(WatchFeedEntry, Alert.entry_id == WatchFeedEntry.id)
        .where(Alert.org_id == actor.org_id)
    )
    if status is not None:
        query = query.where(Alert.status == status.value)
    if severity is not None:
        query = query.where(Alert.severity == severity.value)
    rows = await uow.session.execute(query.order_by(Alert.created_at.desc()))
    return [(a, e) for a, e in rows.all()]


async def get_alert(uow: UnitOfWork, actor: Actor, alert_id: UUID) -> tuple[Alert, WatchFeedEntry]:
    alert = await uow.owned(actor, Alert, alert_id, "Сигнал")
    entry = await uow.owned(actor, WatchFeedEntry, alert.entry_id, "Запись мониторинга")
    return alert, entry


async def dismiss(uow: UnitOfWork, actor: Actor, alert_id: UUID, note: str) -> Alert:
    alert, _ = await get_alert(uow, actor, alert_id)
    if alert.status != AlertStatus.NEW:
        raise TransitionNotAllowed("Сигнал уже обработан")
    alert.status = AlertStatus.DISMISSED.value
    alert.note = note
    await uow.record(actor, "alert.dismissed", alert.id, {"note": note})
    return alert
