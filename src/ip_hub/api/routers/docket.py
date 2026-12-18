from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from ip_hub.api.deps import Reader, UowDep, Writer
from ip_hub.api.schemas import DeadlineClose, DeadlineOut, ForecastOut
from ip_hub.application import analytics, docket
from ip_hub.domain.enums import DeadlineStatus
from ip_hub.infrastructure.db.models import Deadline

router = APIRouter()


@router.get("/deadlines", response_model=list[DeadlineOut], tags=["deadlines"])
async def list_deadlines(
    actor: Reader,
    uow: UowDep,
    status: DeadlineStatus | None = None,
    until: date | None = None,
    subject_id: UUID | None = None,
) -> list[Deadline]:
    return await docket.list_deadlines(uow, actor, status, until, subject_id)


@router.post("/deadlines/{deadline_id}/close", response_model=DeadlineOut, tags=["deadlines"])
async def close(deadline_id: UUID, body: DeadlineClose, actor: Writer, uow: UowDep) -> Deadline:
    return await docket.close_deadline(uow, actor, deadline_id, waive=body.waive, note=body.note)


@router.get("/analytics/portfolio", tags=["analytics"])
async def portfolio_summary(actor: Reader, uow: UowDep) -> dict[str, object]:
    return await analytics.portfolio_summary(uow, actor)


@router.get("/analytics/fee-forecast", response_model=list[ForecastOut], tags=["analytics"])
async def fee_forecast(
    actor: Reader, uow: UowDep, months: Annotated[int, Query(ge=1, le=60)] = 12
) -> list[analytics.ForecastItem]:
    return await analytics.fee_forecast(uow, actor, months)
