from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.ext.asyncio import AsyncEngine

from ip_hub.core.clock import moscow_date
from ip_hub.core.config import Settings
from ip_hub.infrastructure.db.session import SessionFactory, build_engine, build_session_factory
from ip_hub.infrastructure.storage import EvidenceStore, FileEvidenceStore


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    session_factory: SessionFactory
    store: EvidenceStore
    today: Callable[[], date] = field(default=moscow_date)

    async def close(self) -> None:
        await self.engine.dispose()


def build_container(settings: Settings, *, worker: bool = False) -> Container:
    engine = build_engine(settings.database_url, worker=worker)
    return Container(
        settings=settings,
        engine=engine,
        session_factory=build_session_factory(engine),
        store=FileEvidenceStore(settings.storage_dir),
    )
