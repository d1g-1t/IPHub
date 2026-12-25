from redis import Redis

from ip_hub.infrastructure import worker
from tests.conftest import make_settings


def test_exclusive_lock_skips_concurrent_run(redis_url):
    settings = make_settings().model_copy(update={"redis_url": redis_url})
    holder = Redis.from_url(redis_url)
    lock = holder.lock("iphub:lock:scan", timeout=30)
    assert lock.acquire(blocking=False)

    async def job() -> str:
        return "ran"

    assert worker.exclusive(settings, "scan", job) is None
    lock.release()
    assert worker.exclusive(settings, "scan", job) == "ran"
    assert holder.get("iphub:lock:scan") is None
    holder.close()
