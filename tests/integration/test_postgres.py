import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from ip_hub.infrastructure.db.models import Base
from tests.api.helpers import API, ok, party, registered_mark

ROOT = Path(__file__).resolve().parents[2]


async def test_full_flow_on_postgres(client: AsyncClient, admin, attorney, paralegal, stranger):
    owner = await party(client, attorney)
    mark = await registered_mark(
        client, attorney, owner["id"], filing_date="2018-10-20", registration_date="2019-05-01"
    )
    await ok(
        client.post(
            f"{API}/watch/feed",
            json={
                "items": [
                    {
                        "source": "BULLETIN",
                        "reference": "9026000555",
                        "designation": "LUMIORA",
                        "classes": [3],
                        "published_on": "2026-10-01",
                    }
                ]
            },
            headers=attorney,
        )
    )
    alert = (await ok(client.get(f"{API}/watch/alerts", headers=attorney)))[0]
    case = await ok(
        client.post(
            f"{API}/watch/alerts/{alert['id']}/escalate",
            json={
                "trademark_id": mark["id"],
                "infringer_name": "ООО «Тест»",
                "infringer_kind": "LEGAL_ENTITY",
                "forum": "ARBITRAZH",
                "remedies": ["COMPENSATION"],
            },
            headers=attorney,
        ),
        201,
    )
    await ok(
        client.post(
            f"{API}/cases/{case['id']}/evidence",
            files={"file": ("a.pdf", b"%PDF-1.7 test", "application/pdf")},
            data={"captured_on": "2026-10-01"},
            headers=paralegal,
        ),
        201,
    )
    claim = await ok(client.post(f"{API}/cases/{case['id']}/claim", json={"sent_on": "2026-10-12"}, headers=attorney))
    assert claim["earliest_suit"] == "2026-11-12"
    patent = await ok(
        client.post(
            f"{API}/patents",
            json={
                "owner_id": owner["id"],
                "title": "Тест",
                "kind": "INVENTION",
                "filing_date": "2021-08-01",
                "patent_number": "9999201",
                "grant_date": "2023-01-01",
            },
            headers=attorney,
        ),
        201,
    )
    paid = await ok(
        client.post(
            f"{API}/patents/{patent['id']}/payments", json={"first_year": 6, "paid_on": "2026-10-16"}, headers=attorney
        ),
        201,
    )
    assert paid["payment"]["grace"]
    summary = await ok(client.get(f"{API}/analytics/portfolio", headers=attorney))
    assert summary["cases"] == {"CLAIM_SENT": 1}
    assert (await client.get(f"{API}/cases/{case['id']}", headers=stranger)).status_code == 404
    audit = await ok(client.get(f"{API}/audit", params={"entity_id": case["id"]}, headers=admin))
    assert [e["event_type"] for e in audit] == ["case.claim_sent", "case.evidence_added", "case.opened"]


async def test_unique_constraint_enforced(client: AsyncClient, attorney, container):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    async with container.engine.connect() as conn:
        count = await conn.scalar(text("select count(*) from deadlines where subject_id = :id"), {"id": mark["id"]})
    assert count == 3


async def _reset(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.execute(text("drop table if exists alembic_version"))
    await engine.dispose()


def test_migrations_match_models(database_url):
    asyncio.run(_reset(database_url))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")
    command.check(config)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    asyncio.run(_reset(database_url))
