import asyncio
from datetime import date

from ip_hub.infrastructure import worker
from ip_hub.infrastructure.container import Container
from ip_hub.infrastructure.db.models import Base
from tests.conftest import Clock, build_test_container, make_settings


def test_exclusive_without_redis():
    async def job() -> int:
        return 7

    assert worker.exclusive(make_settings(), "x", job) == 7


async def _schema(container: Container) -> None:
    async with container.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def test_tasks_run_against_container(monkeypatch, tmp_path):
    container = build_test_container(
        make_settings(f"sqlite+aiosqlite:///{tmp_path / 'w.db'}"), Clock(date(2026, 10, 16))
    )
    asyncio.run(_schema(container))
    monkeypatch.setattr(worker, "_container", container)
    assert worker.scan_docket_task.run() == {"expired": 0, "overdue": 0, "synced": 0}
    assert worker.run_watch_task.run() == {"processed": 0, "alerts": 0}


def test_container_is_built_lazily(monkeypatch):
    monkeypatch.setattr(worker, "_container", None)
    built = worker.container()
    assert worker.container() is built


def test_beat_schedule_registered():
    assert set(worker.celery_app.conf.beat_schedule) == {"scan-docket", "run-watch"}
