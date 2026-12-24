from datetime import date

from httpx import AsyncClient

from ip_hub.application.jobs import run_watch, scan_docket
from tests.api.helpers import API, ok, party, registered_mark


async def test_close_deadline_and_summary(client: AsyncClient, attorney, viewer):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    deadlines = await ok(
        client.get(f"{API}/deadlines", params={"status": "OPEN", "until": "2026-12-31"}, headers=viewer)
    )
    renewal = next(d for d in deadlines if d["kind"] == "TM_RENEWAL")
    assert (await client.post(f"{API}/deadlines/{renewal['id']}/close", json={}, headers=viewer)).status_code == 403
    done = await ok(client.post(f"{API}/deadlines/{renewal['id']}/close", json={"note": "подано"}, headers=attorney))
    assert done["status"] == "DONE"
    again = await client.post(f"{API}/deadlines/{renewal['id']}/close", json={"waive": True}, headers=attorney)
    assert again.status_code == 422
    summary = await ok(client.get(f"{API}/analytics/portfolio", headers=viewer))
    assert summary["trademarks"] == {"REGISTERED": 1}
    assert summary["non_use_exposed"] == 1
    assert summary["deadlines_overdue"] == 1
    await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/status",
            json={"status": "TERMINATED", "reason": "досрочное прекращение"},
            headers=attorney,
        )
    )
    kinds = {
        d["kind"] for d in await ok(client.get(f"{API}/deadlines", params={"subject_id": mark["id"]}, headers=viewer))
    }
    assert kinds == {"TM_RENEWAL"}


async def test_scan_expires_marks_and_marks_overdue(client: AsyncClient, attorney, container, clock):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    await ok(
        client.post(
            f"{API}/patents",
            json={
                "owner_id": owner["id"],
                "title": "Тестовая полезная модель",
                "kind": "UTILITY_MODEL",
                "filing_date": "2021-12-01",
                "patent_number": "9999101",
                "grant_date": "2022-06-01",
            },
            headers=attorney,
        ),
        201,
    )
    forecast = await ok(client.get(f"{API}/analytics/fee-forecast", params={"months": 24}, headers=attorney))
    assert [item["action"] for item in forecast] == ["Продление", "Поддержание 6–10 гг."]
    result = await scan_docket(container.session_factory, date(2027, 5, 1))
    assert result.expired == 1
    assert result.synced == 2
    refreshed = await ok(client.get(f"{API}/trademarks/{mark['id']}", headers=attorney))
    assert refreshed["status"] == "EXPIRED"
    clock.current = date(2027, 5, 1)
    summary = await ok(client.get(f"{API}/analytics/portfolio", headers=attorney))
    assert summary["trademarks"] == {"EXPIRED": 1}
    assert summary["patents"] == {"GRACE": 1}
    overdue = await ok(client.get(f"{API}/deadlines", params={"status": "OVERDUE"}, headers=attorney))
    assert {d["kind"] for d in overdue} == {"PATENT_MAINTENANCE"}


async def test_scan_handles_grace_forecast(client: AsyncClient, attorney, clock):
    owner = await party(client, attorney)
    await registered_mark(client, attorney, owner["id"], filing_date="2016-09-01", registration_date="2017-06-01")
    await ok(
        client.post(
            f"{API}/patents",
            json={
                "owner_id": owner["id"],
                "title": "Тестовое изобретение",
                "kind": "INVENTION",
                "filing_date": "2021-08-01",
                "patent_number": "9999102",
                "grant_date": "2023-01-01",
            },
            headers=attorney,
        ),
        201,
    )
    forecast = await ok(client.get(f"{API}/analytics/fee-forecast", headers=attorney))
    assert [item["amount"] for item in forecast] == [34500, 25000]


async def test_scan_marks_stale_open_deadlines(client: AsyncClient, attorney, container):
    owner = await party(client, attorney)
    mark = await ok(
        client.post(
            f"{API}/trademarks",
            json={
                "owner_id": owner["id"],
                "designation": "Тестон",
                "classes": [{"number": 9}],
                "filing_date": "2025-01-10",
            },
            headers=attorney,
        ),
        201,
    )
    await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/non-use-proposals",
            json={"sent_on": "2026-10-01", "sender": "X"},
            headers=attorney,
        ),
        422,
    )
    await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/office-actions",
            json={"kind": "PROVISIONAL_REFUSAL_NOTICE", "sent_on": "2026-10-01"},
            headers=attorney,
        ),
        201,
    )
    result = await scan_docket(container.session_factory, date(2027, 6, 1))
    assert result.overdue == 1


async def test_run_watch_job(client: AsyncClient, attorney, container, tenant):
    owner = await party(client, attorney)
    await registered_mark(client, attorney, owner["id"])
    await ok(
        client.post(
            f"{API}/watch/feed",
            json={
                "items": [
                    {
                        "source": "BULLETIN",
                        "reference": "r1",
                        "designation": "Lumiora",
                        "classes": [3],
                        "published_on": "2026-10-01",
                    }
                ],
                "run_matching": False,
            },
            headers=attorney,
        )
    )
    totals = await run_watch(container.session_factory, date(2026, 10, 16), 0.6)
    assert totals == {"processed": 1, "alerts": 1}
    assert await run_watch(container.session_factory, date(2026, 10, 16), 0.6, tenant.org_id) == {
        "processed": 0,
        "alerts": 0,
    }
