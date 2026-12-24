from uuid import UUID

from fastapi import APIRouter

from ip_hub.api.deps import Attorney, ContainerDep, Reader, UowDep, Writer
from ip_hub.api.schemas import AlertDismiss, AlertOut, CaseCreate, CaseOut, FeedImport, FeedItemIn, WatchRunOut
from ip_hub.application import enforcement, watch
from ip_hub.domain.enums import AlertSeverity, AlertStatus
from ip_hub.infrastructure.db.models import Alert, EnforcementCase, WatchFeedEntry

router = APIRouter(prefix="/watch", tags=["watch"])


def alert_out(alert: Alert, entry: WatchFeedEntry) -> AlertOut:
    return AlertOut(
        id=alert.id,
        trademark_id=alert.trademark_id,
        severity=AlertSeverity(alert.severity),
        status=alert.status,
        score=alert.score,
        note=alert.note,
        case_id=alert.case_id,
        entry=FeedItemIn(
            source=entry.source,
            reference=entry.reference,
            designation=entry.designation,
            classes=entry.classes,
            applicant=entry.applicant,
            published_on=entry.published_on,
        ),
    )


@router.post("/feed", response_model=WatchRunOut)
async def import_feed(body: FeedImport, actor: Writer, uow: UowDep, container: ContainerDep) -> WatchRunOut:
    items = [watch.FeedItem(**item.model_dump()) for item in body.items]
    imported, skipped = await watch.import_feed(uow, actor, items)
    processed = alerts = 0
    if body.run_matching:
        processed, alerts = await watch.run_matching(uow, actor.org_id, container.settings.watch_threshold)
    return WatchRunOut(imported=imported, skipped=skipped, processed=processed, alerts=alerts)


@router.get("/alerts", response_model=list[AlertOut])
async def list_alerts(
    actor: Reader, uow: UowDep, status: AlertStatus | None = None, severity: AlertSeverity | None = None
) -> list[AlertOut]:
    return [alert_out(a, e) for a, e in await watch.list_alerts(uow, actor, status, severity)]


@router.post("/alerts/{alert_id}/dismiss", response_model=AlertOut)
async def dismiss(alert_id: UUID, body: AlertDismiss, actor: Writer, uow: UowDep) -> AlertOut:
    alert = await watch.dismiss(uow, actor, alert_id, body.note)
    _, entry = await watch.get_alert(uow, actor, alert.id)
    return alert_out(alert, entry)


@router.post("/alerts/{alert_id}/escalate", response_model=CaseOut, status_code=201)
async def escalate(alert_id: UUID, body: CaseCreate, actor: Attorney, uow: UowDep) -> EnforcementCase:
    return await enforcement.escalate_alert(uow, actor, alert_id, enforcement.CaseInput(**body.model_dump()))
