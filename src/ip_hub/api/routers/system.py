from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query
from sqlalchemy import select

from ip_hub.api.deps import Admin, ContainerDep, Reader, SessionDep, UowDep
from ip_hub.api.schemas import AuditOut, CalendarOut, LoginRequest, TokenResponse, UserCreate, UserOut
from ip_hub.application import accounts
from ip_hub.core.security import issue_token
from ip_hub.domain.calendar import DECREES, non_working_days
from ip_hub.domain.enums import UserRole
from ip_hub.infrastructure.db.models import AuditEvent, User

router = APIRouter()


@router.get("/health", tags=["system"])
async def health(session: SessionDep) -> dict[str, str]:
    await session.execute(select(1))
    return {"status": "ok"}


@router.post("/auth/login", response_model=TokenResponse, tags=["auth"])
async def login(body: LoginRequest, session: SessionDep, container: ContainerDep) -> TokenResponse:
    user = await accounts.authenticate(session, body.email, body.password)
    ttl = container.settings.token_ttl_seconds
    token = issue_token(
        container.settings.token_secret.get_secret_value(), user.id, user.org_id, UserRole(user.role), ttl
    )
    return TokenResponse(access_token=token, expires_in=ttl)


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
async def me(actor: Reader, session: SessionDep) -> User | None:
    return await session.get(User, actor.user_id)


@router.post("/users", response_model=UserOut, status_code=201, tags=["auth"])
async def create_user(body: UserCreate, actor: Admin, uow: UowDep) -> User:
    return await accounts.create_user(uow, actor, body.email, body.password, body.role)


@router.get("/users", response_model=list[UserOut], tags=["auth"])
async def list_users(actor: Admin, uow: UowDep) -> list[User]:
    return await accounts.list_users(uow, actor)


@router.get("/reference/calendar/{year}", response_model=CalendarOut, tags=["reference"])
async def production_calendar(year: Annotated[int, Path(ge=2000, le=2100)]) -> CalendarOut:
    decree = DECREES.get(year)
    return CalendarOut(
        year=year,
        non_working_days=sorted(d for d in non_working_days(year) if d.year == year),
        provisional=decree is None,
        basis=["ч. 1, 2 ст. 112 ТК РФ", decree.act if decree else "Постановление о переносе выходных не издано"],
    )


@router.get("/audit", response_model=list[AuditOut], tags=["audit"])
async def audit(
    actor: Admin,
    uow: UowDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    entity_id: UUID | None = None,
) -> list[AuditEvent]:
    return await uow.audit(actor, limit, offset, entity_id)
