import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from ip_hub.api.app import create_app
from ip_hub.core.config import Settings
from ip_hub.core.security import hash_password
from ip_hub.domain.enums import UserRole
from ip_hub.infrastructure.container import Container
from ip_hub.infrastructure.db.models import Base, Organization, User
from ip_hub.infrastructure.db.session import build_engine, build_session_factory
from ip_hub.infrastructure.storage import MemoryEvidenceStore

PASSWORD = "test-password-123"
TOKEN_SECRET = "test-token-secret-not-for-production-use"
_hash: list[str] = []
os.environ.setdefault("IPHUB_TOKEN_SECRET", TOKEN_SECRET)
os.environ.setdefault("IPHUB_DATABASE_URL", "sqlite+aiosqlite:///:memory:")


def password_hash() -> str:
    if not _hash:
        _hash.append(hash_password(PASSWORD))
    return _hash[0]


@dataclass
class Clock:
    current: date = date(2026, 10, 16)

    def __call__(self) -> date:
        return self.current


@dataclass
class Tenant:
    org_id: UUID
    users: dict[UserRole, UUID] = field(default_factory=dict)


def make_settings(database_url: str = "sqlite+aiosqlite:///:memory:") -> Settings:
    return Settings(app_env="test", database_url=database_url, token_secret=TOKEN_SECRET)


def build_test_container(settings: Settings, clock: Clock) -> Container:
    engine = build_engine(settings.database_url)
    return Container(
        settings=settings,
        engine=engine,
        session_factory=build_session_factory(engine),
        store=MemoryEvidenceStore(),
        today=clock,
    )


async def create_tenant(container: Container, name: str, prefix: str) -> Tenant:
    async with container.session_factory() as session:
        org = Organization(name=name)
        session.add(org)
        await session.flush()
        tenant = Tenant(org.id)
        for role in UserRole:
            user = User(
                org_id=org.id,
                email=f"{prefix}-{role.value.lower()}@example.test",
                password_hash=password_hash(),
                role=role.value,
            )
            session.add(user)
            await session.flush()
            tenant.users[role] = user.id
        await session.commit()
    return tenant


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def container(clock: Clock) -> AsyncIterator[Container]:
    built = build_test_container(make_settings(), clock)
    async with built.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield built
    await built.close()


@pytest.fixture
async def client(container: Container) -> AsyncIterator[AsyncClient]:
    app = create_app(container=container)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture
async def tenant(container: Container) -> Tenant:
    return await create_tenant(container, "Тестовое патентное бюро", "a")


@pytest.fixture
async def other_tenant(container: Container) -> Tenant:
    return await create_tenant(container, "Другое бюро", "b")


async def login(client: AsyncClient, prefix: str, role: UserRole) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login", json={"email": f"{prefix}-{role.value.lower()}@example.test", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def admin(client: AsyncClient, tenant: Tenant) -> dict[str, str]:
    return await login(client, "a", UserRole.ADMIN)


@pytest.fixture
async def attorney(client: AsyncClient, tenant: Tenant) -> dict[str, str]:
    return await login(client, "a", UserRole.ATTORNEY)


@pytest.fixture
async def paralegal(client: AsyncClient, tenant: Tenant) -> dict[str, str]:
    return await login(client, "a", UserRole.PARALEGAL)


@pytest.fixture
async def viewer(client: AsyncClient, tenant: Tenant) -> dict[str, str]:
    return await login(client, "a", UserRole.VIEWER)


@pytest.fixture
async def stranger(client: AsyncClient, other_tenant: Tenant) -> dict[str, str]:
    return await login(client, "b", UserRole.ADMIN)
