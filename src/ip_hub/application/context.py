from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ip_hub.domain.enums import UserRole
from ip_hub.domain.errors import NotFound
from ip_hub.infrastructure.db.models import AuditEvent


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: UUID
    org_id: UUID
    role: UserRole


@dataclass
class UnitOfWork:
    session: AsyncSession
    today: Callable[[], date]

    async def owned[T](self, actor: Actor, model: type[T], entity_id: UUID, label: str) -> T:
        entity = await self.session.get(model, entity_id)
        if entity is None or getattr(entity, "org_id", None) != actor.org_id:
            raise NotFound(f"{label} не найден(а)")
        return entity

    async def record(self, actor: Actor, event: str, entity_id: UUID | None, payload: dict[str, Any]) -> None:
        self.session.add(
            AuditEvent(
                org_id=actor.org_id, actor_id=actor.user_id, event_type=event, entity_id=entity_id, payload=payload
            )
        )
        await self.session.flush()

    async def all(self, query: Any) -> list[Any]:
        return list((await self.session.execute(query)).scalars())

    async def audit(self, actor: Actor, limit: int, offset: int, entity_id: UUID | None) -> list[AuditEvent]:
        query = select(AuditEvent).where(AuditEvent.org_id == actor.org_id)
        if entity_id is not None:
            query = query.where(AuditEvent.entity_id == entity_id)
        return await self.all(query.order_by(AuditEvent.id.desc()).limit(limit).offset(offset))
