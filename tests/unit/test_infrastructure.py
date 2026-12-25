from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from ip_hub.api.app import create_app
from ip_hub.core import clock
from ip_hub.core.config import Settings, get_settings
from ip_hub.core.logging import configure_logging
from ip_hub.core.security import issue_token, read_token
from ip_hub.domain.enums import UserRole
from ip_hub.domain.errors import AuthError
from ip_hub.infrastructure.container import build_container
from ip_hub.infrastructure.db.session import build_engine
from ip_hub.infrastructure.storage import FileEvidenceStore, MemoryEvidenceStore, digest_of
from tests.conftest import TOKEN_SECRET


def test_moscow_date():
    assert clock.moscow_date(datetime(2026, 10, 15, 22, 30, tzinfo=UTC)) == date(2026, 10, 16)
    assert isinstance(clock.moscow_date(), date)
    assert clock.utcnow().tzinfo is UTC


def test_token_roundtrip_and_tampering():
    user, org = uuid4(), uuid4()
    token = issue_token(TOKEN_SECRET, user, org, UserRole.ATTORNEY, 60)
    payload = read_token(TOKEN_SECRET, token)
    assert payload["sub"] == str(user)
    with pytest.raises(AuthError):
        read_token("another-secret-another-secret-123456", token)
    with pytest.raises(AuthError):
        read_token(TOKEN_SECRET, "v4.local.garbage")


def test_settings_and_logging(monkeypatch):
    settings = Settings(token_secret=TOKEN_SECRET, app_env="prod", redis_url="redis://localhost:1/0")
    assert not settings.docs_enabled
    assert settings.celery_broker == "redis://localhost:1/0"
    assert Settings(token_secret=TOKEN_SECRET, redis_url=None).celery_broker == "memory://"
    monkeypatch.setenv("IPHUB_TOKEN_SECRET", TOKEN_SECRET)
    get_settings.cache_clear()
    assert get_settings().token_secret.get_secret_value() == TOKEN_SECRET
    get_settings.cache_clear()
    configure_logging("WARNING")


async def test_file_store(tmp_path):
    store = FileEvidenceStore(tmp_path)
    digest = await store.put(b"evidence")
    assert digest == digest_of(b"evidence")
    assert await store.put(b"evidence") == digest
    assert await store.get(digest) == b"evidence"
    assert (tmp_path / digest[:2] / digest).exists()
    with pytest.raises(KeyError):
        await store.get("0" * 64)
    with pytest.raises(KeyError):
        await store.get("../../etc/passwd")
    memory = MemoryEvidenceStore()
    assert await memory.get(await memory.put(b"x")) == b"x"


async def test_engines_and_container(tmp_path):
    file_url = f"sqlite+aiosqlite:///{tmp_path / 'a.db'}"
    for engine in (build_engine(file_url), build_engine(file_url, worker=True)):
        await engine.dispose()
    container = build_container(Settings(token_secret=TOKEN_SECRET, database_url=file_url, storage_dir=tmp_path))
    assert isinstance(container.store, FileEvidenceStore)
    await container.close()


async def test_app_lifespan_builds_container(tmp_path):
    settings = Settings(
        token_secret=TOKEN_SECRET, database_url=f"sqlite+aiosqlite:///{tmp_path / 'b.db'}", storage_dir=tmp_path
    )
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
    ):
        assert (await http.get("/api/v1/health")).status_code == 200
        assert (await http.get("/openapi.json")).status_code == 200
