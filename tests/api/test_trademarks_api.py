from httpx import AsyncClient

from tests.api.helpers import API, FAKE_INN, FAKE_OGRN, ok, party, registered_mark


async def test_party_identifier_checks(client: AsyncClient, paralegal, viewer):
    created = await party(client, paralegal, inn=FAKE_INN, ogrn=FAKE_OGRN)
    assert created["inn"] == FAKE_INN
    bad = await client.post(
        f"{API}/parties", json={"name": "X", "kind": "LEGAL_ENTITY", "inn": "0000000010"}, headers=paralegal
    )
    assert bad.status_code == 422
    assert (
        await client.post(f"{API}/parties", json={"name": "X", "kind": "CITIZEN"}, headers=viewer)
    ).status_code == 403
    assert len(await ok(client.get(f"{API}/parties", headers=viewer))) == 1


async def test_registration_renewal_and_deadlines(client: AsyncClient, attorney):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    assert mark["status"] == "REGISTERED"
    assert mark["expiry_date"] == "2026-10-20"
    deadlines = await ok(client.get(f"{API}/deadlines", params={"subject_id": mark["id"]}, headers=attorney))
    kinds = {d["kind"]: d for d in deadlines}
    assert kinds["TM_RENEWAL"]["due_on"] == "2026-10-20"
    assert kinds["TM_RENEWAL_GRACE"]["due_on"] == "2027-04-20"
    assert kinds["TM_NON_USE_EXPOSURE"]["status"] == "OVERDUE"
    forecast = await ok(client.get(f"{API}/analytics/fee-forecast", headers=attorney))
    assert forecast[0]["amount"] == 22000 + 2000 * 0
    renewed = await ok(
        client.post(f"{API}/trademarks/{mark['id']}/renewals", json={"filed_on": "2026-10-16"}, headers=attorney)
    )
    assert renewed["phase"] == "OPEN"
    assert renewed["trademark"]["expiry_date"] == "2036-10-20"
    assert renewed["fee"]["total"] == 22000
    after = await ok(
        client.get(f"{API}/deadlines", params={"subject_id": mark["id"], "status": "OPEN"}, headers=attorney)
    )
    assert {d["due_on"] for d in after if d["kind"] == "TM_RENEWAL"} == {"2036-10-20"}
    early = await client.post(
        f"{API}/trademarks/{mark['id']}/renewals", json={"filed_on": "2026-10-16"}, headers=attorney
    )
    assert early.status_code == 422
    assert "не ранее" in early.json()["message"]


async def test_renewal_rejected_for_filed_mark_and_future(client: AsyncClient, attorney):
    owner = await party(client, attorney)
    mark = await ok(
        client.post(
            f"{API}/trademarks",
            json={
                "owner_id": owner["id"],
                "designation": "Тестон",
                "classes": [{"number": 9}],
                "filing_date": "2026-01-10",
            },
            headers=attorney,
        ),
        201,
    )
    assert (
        await client.post(f"{API}/trademarks/{mark['id']}/renewals", json={"filed_on": "2026-10-16"}, headers=attorney)
    ).status_code == 409
    future = await client.post(
        f"{API}/trademarks",
        json={
            "owner_id": owner["id"],
            "designation": "Тестон",
            "classes": [{"number": 9}],
            "filing_date": "2027-01-10",
        },
        headers=attorney,
    )
    assert future.status_code == 422
    bad_reg = await client.post(
        f"{API}/trademarks/{mark['id']}/registration",
        json={"registration_number": "9000002", "registration_date": "2025-01-01"},
        headers=attorney,
    )
    assert bad_reg.status_code == 422
    bad_pub = await client.post(
        f"{API}/trademarks/{mark['id']}/registration",
        json={"registration_number": "9000002", "registration_date": "2026-05-01", "publication_date": "2026-04-01"},
        headers=attorney,
    )
    assert bad_pub.status_code == 422


async def test_office_actions_and_status(client: AsyncClient, attorney, paralegal):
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
            headers=paralegal,
        ),
        201,
    )
    action = await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/office-actions",
            json={"kind": "REQUEST_FOR_MATERIALS", "sent_on": "2026-09-01", "extension_months": 1},
            headers=paralegal,
        ),
        201,
    )
    assert action["response_due"] == "2027-01-11"
    listed = await ok(client.get(f"{API}/trademarks/{mark['id']}/office-actions", headers=paralegal))
    assert len(listed) == 1
    deadlines = await ok(client.get(f"{API}/deadlines", params={"subject_id": mark["id"]}, headers=paralegal))
    assert [d["kind"] for d in deadlines] == ["TM_OFFICE_ACTION"]
    answered = await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/office-actions/{action['id']}/answer",
            json={"responded_on": "2026-10-10"},
            headers=paralegal,
        )
    )
    assert answered["responded_on"] == "2026-10-10"
    again = await client.post(
        f"{API}/trademarks/{mark['id']}/office-actions/{action['id']}/answer",
        json={"responded_on": "2026-10-11"},
        headers=paralegal,
    )
    assert again.status_code == 409
    assert await ok(client.get(f"{API}/deadlines", params={"subject_id": mark["id"]}, headers=paralegal)) == []
    refusal = await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/office-actions",
            json={"kind": "REFUSAL_DECISION", "sent_on": "2026-06-01"},
            headers=paralegal,
        ),
        201,
    )
    late = await client.post(
        f"{API}/trademarks/{mark['id']}/office-actions/{refusal['id']}/answer",
        json={"responded_on": "2026-10-15"},
        headers=paralegal,
    )
    assert late.status_code == 422
    assert late.json()["code"] == "deadline_missed"
    assert (
        await client.post(
            f"{API}/trademarks/{mark['id']}/status", json={"status": "REFUSED", "reason": "x"}, headers=paralegal
        )
    ).status_code == 403
    refused = await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/status", json={"status": "REFUSED", "reason": "отказ"}, headers=attorney
        )
    )
    assert refused["status"] == "REFUSED"
    wrong = await client.post(
        f"{API}/trademarks/{mark['id']}/status", json={"status": "TERMINATED", "reason": "x"}, headers=attorney
    )
    assert wrong.status_code == 409
    assert len(await ok(client.get(f"{API}/trademarks", params={"status": "REFUSED"}, headers=paralegal))) == 1


async def test_office_action_rejected_after_registration(client: AsyncClient, attorney):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    response = await client.post(
        f"{API}/trademarks/{mark['id']}/office-actions",
        json={"kind": "REFUSAL_DECISION", "sent_on": "2026-06-01"},
        headers=attorney,
    )
    assert response.status_code == 409
    bogus = await client.post(
        f"{API}/trademarks/{mark['id']}/office-actions/{mark['id']}/answer",
        json={"responded_on": "2026-06-01"},
        headers=attorney,
    )
    assert bogus.status_code == 422


async def test_use_evidence_and_non_use(client: AsyncClient, attorney):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    risk = await ok(client.get(f"{API}/trademarks/{mark['id']}/non-use-risk", headers=attorney))
    assert risk["vulnerable_now"]
    assert risk["classes_without_recent_use"] == [3, 35]
    await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/use-evidence",
            json={"used_on": "2026-03-01", "nice_class": 3, "description": "Товарная накладная (тестовая)"},
            headers=attorney,
        ),
        201,
    )
    risk = await ok(client.get(f"{API}/trademarks/{mark['id']}/non-use-risk", headers=attorney))
    assert not risk["vulnerable_now"]
    assert risk["vulnerable_from"] == "2029-03-02"
    assert risk["classes_without_recent_use"] == [35]
    wrong_class = await client.post(
        f"{API}/trademarks/{mark['id']}/use-evidence",
        json={"used_on": "2026-03-01", "nice_class": 9, "description": "x"},
        headers=attorney,
    )
    assert wrong_class.status_code == 422
    future = await client.post(
        f"{API}/trademarks/{mark['id']}/use-evidence",
        json={"used_on": "2027-03-01", "nice_class": 3, "description": "x"},
        headers=attorney,
    )
    assert future.status_code == 422


async def test_non_use_proposal_and_timeline(client: AsyncClient, attorney):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    proposal = await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/non-use-proposals",
            json={"sent_on": "2026-10-01", "sender": "ООО «Тест-Заявитель»"},
            headers=attorney,
        ),
        201,
    )
    assert proposal["reply_until"]["nominal_end"] == "2026-12-01"
    assert proposal["lawsuit_until"]["nominal_end"] == "2026-12-31"
    timeline = await ok(client.get(f"{API}/trademarks/{mark['id']}/timeline", headers=attorney))
    assert timeline[0]["event"] == "Подача заявки"
    assert any("пп. 6, 7, 10" in e["event"] for e in timeline)
    unregistered = await ok(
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
    for path in ("non-use-risk",):
        assert (await client.get(f"{API}/trademarks/{unregistered['id']}/{path}", headers=attorney)).status_code == 422
    resp = await client.post(
        f"{API}/trademarks/{unregistered['id']}/non-use-proposals",
        json={"sent_on": "2026-10-01", "sender": "X"},
        headers=attorney,
    )
    assert resp.status_code == 422


async def test_tenant_isolation(client: AsyncClient, attorney, stranger):
    owner = await party(client, attorney)
    mark = await registered_mark(client, attorney, owner["id"])
    assert (await client.get(f"{API}/trademarks/{mark['id']}", headers=stranger)).status_code == 404
    assert await ok(client.get(f"{API}/trademarks", headers=stranger)) == []
    foreign = await client.post(
        f"{API}/trademarks",
        json={"owner_id": owner["id"], "designation": "X", "classes": [{"number": 9}], "filing_date": "2025-01-10"},
        headers=stranger,
    )
    assert foreign.status_code == 404
