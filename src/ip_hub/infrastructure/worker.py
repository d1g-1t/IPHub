import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from celery import Celery
from redis import Redis

from ip_hub.application.jobs import run_watch, scan_docket
from ip_hub.core.config import Settings, get_settings
from ip_hub.core.logging import configure_logging
from ip_hub.infrastructure.container import Container, build_container

settings = get_settings()
configure_logging()

celery_app = Celery("ip_hub", broker=settings.celery_broker)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "scan-docket": {"task": "iphub.scan_docket", "schedule": settings.docket_scan_seconds},
        "run-watch": {"task": "iphub.run_watch", "schedule": settings.docket_scan_seconds},
    },
)

_container: Container | None = None


def container() -> Container:
    global _container
    if _container is None:
        _container = build_container(get_settings(), worker=True)
    return _container


def exclusive[T](config: Settings, name: str, job: Callable[[], Coroutine[Any, Any, T]]) -> T | None:
    if not config.redis_url:
        return asyncio.run(job())
    client = Redis.from_url(config.redis_url)
    lock = client.lock(f"iphub:lock:{name}", timeout=600, blocking=False)
    if not lock.acquire():
        client.close()
        return None
    try:
        return asyncio.run(job())
    finally:
        lock.release()
        client.close()


@celery_app.task(name="iphub.scan_docket")
def scan_docket_task() -> dict[str, int] | None:
    c = container()
    result = exclusive(c.settings, "scan_docket", lambda: scan_docket(c.session_factory, c.today()))
    return None if result is None else {"expired": result.expired, "overdue": result.overdue, "synced": result.synced}


@celery_app.task(name="iphub.run_watch")
def run_watch_task() -> dict[str, int] | None:
    c = container()
    return exclusive(
        c.settings, "run_watch", lambda: run_watch(c.session_factory, c.today(), c.settings.watch_threshold)
    )
