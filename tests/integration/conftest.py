import os
from collections.abc import AsyncIterator, Iterator

import pytest
from redis import Redis

from ip_hub.infrastructure.container import Container
from ip_hub.infrastructure.db.models import Base
from tests.conftest import Clock, build_test_container, make_settings

DATABASE_URL = os.environ.get("IPHUB_TEST_DATABASE_URL")
REDIS_URL = os.environ.get("IPHUB_TEST_REDIS_URL")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in item.path.parts:
            item.add_marker(pytest.mark.integration)


@pytest.fixture
def database_url() -> str:
    if not DATABASE_URL:
        pytest.skip("IPHUB_TEST_DATABASE_URL не задан")
    return DATABASE_URL


@pytest.fixture
async def container(clock: Clock, database_url: str) -> AsyncIterator[Container]:
    built = build_test_container(make_settings(database_url), clock)
    async with built.engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield built
    async with built.engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await built.close()


@pytest.fixture
def redis_url() -> Iterator[str]:
    if not REDIS_URL:
        pytest.skip("IPHUB_TEST_REDIS_URL не задан")
    client = Redis.from_url(REDIS_URL)
    client.flushdb()
    yield REDIS_URL
    client.flushdb()
    client.close()
