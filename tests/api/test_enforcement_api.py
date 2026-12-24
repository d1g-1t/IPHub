from httpx import AsyncClient

from tests.api.helpers import API, ok, party, registered_mark

FEED = [
    {
        "source": "BULLETIN",
        "reference": "9026000101",
        "designation": "LUMIORA",
        "classes": [3],
        "applicant": "ООО «Тест-Конкурент»",
        "published_on": "2026-10-01",
    },
    {
        "source": "MARKETPLACE",
        "reference": "sku-1",
        "designation": "Совсем другое",
        "classes": [12],
        "published_on": "2026-10-02",
    },
    {
        "source": "DOMAIN",
        "reference": "9016000001",
        "designation": "Лумиора",
        "classes": [3],
        "published_on": "2026-10-02",
    },
]


async def setup_mark(client, headers):
    owner = await party(client, headers)
    return await registered_mark(client, headers, owner["id"], filing_date="2018-10-20", registration_date="2019-05-01")


async def test_watch_import_dedup_and_alerts(client: AsyncClient, attorney, viewer):
    mark = await setup_mark(client, attorney)
    run = await ok(client.post(f"{API}/watch/feed", json={"items": [*FEED, FEED[0]]}, headers=attorney))
    assert run == {"imported": 3, "skipped": 1, "processed": 3, "alerts": 1}
    again = await ok(client.post(f"{API}/watch/feed", json={"items": FEED, "run_matching": False}, headers=attorney))
    assert again["skipped"] == 3
    alerts = await ok(client.get(f"{API}/watch/alerts", params={"status": "NEW", "severity": "HIGH"}, headers=viewer))
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["trademark_id"] == mark["id"]
    assert alert["entry"]["designation"] == "LUMIORA"
    dismissed = await ok(
        client.post(f"{API}/watch/alerts/{alert['id']}/dismiss", json={"note": "проверено"}, headers=attorney)
    )
    assert dismissed["status"] == "DISMISSED"
    assert (
        await client.post(f"{API}/watch/alerts/{alert['id']}/dismiss", json={"note": "x"}, headers=attorney)
    ).status_code == 409


async def test_escalation_to_case_and_full_flow(client: AsyncClient, attorney, paralegal, clock):
    mark = await setup_mark(client, attorney)
    await ok(client.post(f"{API}/watch/feed", json={"items": FEED}, headers=attorney))
    alert = (await ok(client.get(f"{API}/watch/alerts", headers=attorney)))[0]
    case_body = {
        "trademark_id": mark["id"],
        "infringer_name": "ООО «Тест-Конкурент»",
        "infringer_kind": "LEGAL_ENTITY",
        "forum": "ARBITRAZH",
        "remedies": ["INJUNCTION", "COMPENSATION"],
    }
    wrong = await client.post(
        f"{API}/watch/alerts/{alert['id']}/escalate", json={**case_body, "trademark_id": alert["id"]}, headers=attorney
    )
    assert wrong.status_code == 422
    case = await ok(client.post(f"{API}/watch/alerts/{alert['id']}/escalate", json=case_body, headers=attorney), 201)
    assert case["stage"] == "DETECTED"
    assert (
        await client.post(f"{API}/watch/alerts/{alert['id']}/escalate", json=case_body, headers=attorney)
    ).status_code == 409
    detail = await ok(client.get(f"{API}/cases/{case['id']}", headers=paralegal))
    assert detail["requirement"]["required"]
    assert detail["requirement"]["earliest_suit"] is None
    early_claim = await client.post(f"{API}/cases/{case['id']}/claim", json={"sent_on": "2026-10-10"}, headers=attorney)
    assert early_claim.status_code == 409
    files = {"file": ("screen.png", b"\x89PNG fake screenshot", "image/png")}
    evidence = await ok(
        client.post(
            f"{API}/cases/{case['id']}/evidence",
            files=files,
            data={"captured_on": "2026-10-05", "description": "Скриншот"},
            headers=paralegal,
        ),
        201,
    )
    assert len(evidence["sha256"]) == 64
    dup = await client.post(
        f"{API}/cases/{case['id']}/evidence", files=files, data={"captured_on": "2026-10-05"}, headers=paralegal
    )
    assert dup.status_code == 409
    exe = await client.post(
        f"{API}/cases/{case['id']}/evidence",
        files={"file": ("a.exe", b"MZ", "application/x-msdownload")},
        data={"captured_on": "2026-10-05"},
        headers=paralegal,
    )
    assert exe.status_code == 422
    empty = await client.post(
        f"{API}/cases/{case['id']}/evidence",
        files={"file": ("a.txt", b"", "text/plain")},
        data={"captured_on": "2026-10-05"},
        headers=paralegal,
    )
    assert empty.status_code == 422
    future = await client.post(
        f"{API}/cases/{case['id']}/evidence",
        files={"file": ("a.txt", b"x", "text/plain")},
        data={"captured_on": "2027-10-05"},
        headers=paralegal,
    )
    assert future.status_code == 422
    listed = await ok(client.get(f"{API}/cases/{case['id']}/evidence", headers=paralegal))
    assert len(listed) == 1
    content = await client.get(f"{API}/cases/{case['id']}/evidence/{evidence['id']}/content", headers=paralegal)
    assert content.content == b"\x89PNG fake screenshot"
    assert content.headers["x-content-sha256"] == evidence["sha256"]
    assert (
        await client.get(f"{API}/cases/{case['id']}/evidence/{case['id']}/content", headers=paralegal)
    ).status_code == 404
    manifest = await ok(client.get(f"{API}/cases/{case['id']}/manifest", headers=paralegal))
    assert manifest["items"][0]["sha256"] == evidence["sha256"]
    assert len(manifest["manifest_sha256"]) == 64
    assert (
        await client.post(
            f"{API}/cases/{case['id']}/claim/refusal", json={"received_on": "2026-10-10"}, headers=paralegal
        )
    ).status_code == 422
    assert (
        await client.post(f"{API}/cases/{case['id']}/claim", json={"sent_on": "2026-11-10"}, headers=attorney)
    ).status_code == 422
    claim = await ok(client.post(f"{API}/cases/{case['id']}/claim", json={"sent_on": "2026-10-12"}, headers=attorney))
    assert claim["earliest_suit"] == "2026-11-12"
    deadlines = await ok(client.get(f"{API}/deadlines", params={"subject_id": case["id"]}, headers=attorney))
    assert deadlines[0]["kind"] == "CLAIM_ANSWER"
    assert (
        await client.post(f"{API}/cases/{case['id']}/stage", json={"stage": "CLAIM_SENT"}, headers=attorney)
    ).status_code == 422
    blocked = await client.post(f"{API}/cases/{case['id']}/stage", json={"stage": "LAWSUIT"}, headers=attorney)
    assert blocked.status_code == 409
    assert "1252" in blocked.json()["basis"]
    assert (
        await client.post(
            f"{API}/cases/{case['id']}/claim/refusal", json={"received_on": "2026-10-01"}, headers=paralegal
        )
    ).status_code == 422
    await ok(
        client.post(f"{API}/cases/{case['id']}/claim/refusal", json={"received_on": "2026-10-14"}, headers=paralegal)
    )
    lawsuit = await ok(
        client.post(
            f"{API}/cases/{case['id']}/stage",
            json={"stage": "LAWSUIT", "compensation_claimed": "500000.00"},
            headers=attorney,
        )
    )
    assert lawsuit["stage"] == "LAWSUIT"
    assert lawsuit["compensation_claimed"] == "500000.00"
    takedown = await ok(
        client.post(
            f"{API}/cases/{case['id']}/takedowns",
            json={"platform": "Тест-маркетплейс", "url": "https://market.example.com/item/1", "sent_on": "2026-10-15"},
            headers=paralegal,
        ),
        201,
    )
    assert takedown["status"] == "SENT"
    assert "289-ФЗ" in takedown["basis"][0]
    assert (
        await client.post(
            f"{API}/cases/{case['id']}/takedowns",
            json={"platform": "X", "url": "https://x.example.com", "sent_on": "2026-12-15"},
            headers=paralegal,
        )
    ).status_code == 422
    early = await client.post(
        f"{API}/cases/{case['id']}/takedowns/{takedown['id']}",
        json={"status": "REMOVED", "resolved_on": "2026-10-01"},
        headers=paralegal,
    )
    assert early.status_code == 422
    resolved = await ok(
        client.post(
            f"{API}/cases/{case['id']}/takedowns/{takedown['id']}",
            json={"status": "REMOVED", "resolved_on": "2026-10-16"},
            headers=paralegal,
        )
    )
    assert resolved["status"] == "REMOVED"
    assert (
        await client.post(
            f"{API}/cases/{case['id']}/takedowns/{takedown['id']}",
            json={"status": "REJECTED", "resolved_on": "2026-10-16"},
            headers=paralegal,
        )
    ).status_code == 409
    assert (
        await client.post(
            f"{API}/cases/{case['id']}/takedowns/{case['id']}",
            json={"status": "REJECTED", "resolved_on": "2026-10-16"},
            headers=paralegal,
        )
    ).status_code == 404
    assert len(await ok(client.get(f"{API}/cases/{case['id']}/takedowns", headers=paralegal))) == 1
    closed = await ok(client.post(f"{API}/cases/{case['id']}/stage", json={"stage": "CLOSED"}, headers=attorney))
    assert closed["stage"] == "CLOSED"
    assert (
        await client.post(
            f"{API}/cases/{case['id']}/evidence",
            files={"file": ("b.txt", b"y", "text/plain")},
            data={"captured_on": "2026-10-05"},
            headers=paralegal,
        )
    ).status_code == 409
    assert (
        await client.post(
            f"{API}/cases/{case['id']}/takedowns",
            json={"platform": "X", "url": "https://x.example.com", "sent_on": "2026-10-15"},
            headers=paralegal,
        )
    ).status_code == 409
    assert len(await ok(client.get(f"{API}/cases", params={"stage": "CLOSED"}, headers=paralegal))) == 1


async def test_case_without_claim_requirement(client: AsyncClient, attorney):
    mark = await setup_mark(client, attorney)
    body = {
        "trademark_id": mark["id"],
        "infringer_name": "Тестов Т. Т.",
        "infringer_kind": "CITIZEN",
        "forum": "GENERAL",
        "remedies": ["DAMAGES"],
    }
    case = await ok(client.post(f"{API}/cases", json=body, headers=attorney), 201)
    await ok(
        client.post(
            f"{API}/cases/{case['id']}/evidence",
            files={"file": ("a.txt", b"evidence", "text/plain")},
            data={"captured_on": "2026-10-05"},
            headers=attorney,
        ),
        201,
    )
    claim = await ok(
        client.post(
            f"{API}/cases/{case['id']}/claim", json={"sent_on": "2026-10-12", "contract_days": 10}, headers=attorney
        )
    )
    assert not claim["required"]
    lawsuit = await ok(client.post(f"{API}/cases/{case['id']}/stage", json={"stage": "LAWSUIT"}, headers=attorney))
    assert lawsuit["stage"] == "LAWSUIT"


async def test_case_requires_registered_mark(client: AsyncClient, attorney):
    owner = await party(client, attorney)
    filed = await ok(
        client.post(
            f"{API}/trademarks",
            json={"owner_id": owner["id"], "designation": "X", "classes": [{"number": 3}], "filing_date": "2026-01-01"},
            headers=attorney,
        ),
        201,
    )
    body = {
        "trademark_id": filed["id"],
        "infringer_name": "X",
        "infringer_kind": "CITIZEN",
        "forum": "GENERAL",
        "remedies": ["DAMAGES"],
    }
    assert (await client.post(f"{API}/cases", json=body, headers=attorney)).status_code == 422
