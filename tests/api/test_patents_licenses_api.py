from httpx import AsyncClient

from tests.api.helpers import API, ok, party, registered_mark


async def patent(client: AsyncClient, headers, owner_id: str, **extra):
    body = {
        "owner_id": owner_id,
        "title": "Способ тестовой обработки данных",
        "kind": "INVENTION",
        "filing_date": "2020-05-05",
        "patent_number": "9999001",
        "grant_date": "2022-03-01",
        **extra,
    }
    return await ok(client.post(f"{API}/patents", json=body, headers=headers), 201)


async def test_patent_lifecycle_and_payments(client: AsyncClient, attorney, paralegal, clock):
    owner = await party(client, attorney)
    created = await patent(client, attorney, owner["id"])
    assert len(await ok(client.get(f"{API}/patents", headers=attorney))) == 1
    assert (await ok(client.get(f"{API}/patents/{created['id']}", headers=attorney)))["kind"] == "INVENTION"
    schedule = await ok(client.get(f"{API}/patents/{created['id']}/maintenance", headers=attorney))
    assert schedule["state"]["status"] == "LAPSED_RESTORABLE"
    deadlines = await ok(client.get(f"{API}/deadlines", params={"subject_id": created["id"]}, headers=attorney))
    assert [d["kind"] for d in deadlines] == ["PATENT_RESTORATION"]
    late = await client.post(
        f"{API}/patents/{created['id']}/payments", json={"first_year": 6, "paid_on": "2026-10-01"}, headers=attorney
    )
    assert late.status_code == 422
    assert late.json()["code"] == "deadline_missed"
    assert (
        await client.post(
            f"{API}/patents/{created['id']}/payments",
            json={"first_year": 6, "paid_on": "2026-10-01"},
            headers=paralegal,
        )
    ).status_code == 403
    restored = await ok(
        client.post(
            f"{API}/patents/{created['id']}/payments",
            json={"first_year": 6, "paid_on": "2026-10-01", "restoration": True},
            headers=attorney,
        ),
        201,
    )
    assert restored["fee"]["lines"][0]["code"] == "1.21"
    assert restored["payment"]["restoration"]
    assert restored["state"]["status"] == "IN_FORCE"
    assert restored["state"]["next_period"]["first_year"] == 11
    payments = await ok(client.get(f"{API}/patents/{created['id']}/payments", headers=attorney))
    assert len(payments) == 1
    wrong_order = await client.post(
        f"{API}/patents/{created['id']}/payments", json={"first_year": 16, "paid_on": "2026-10-01"}, headers=attorney
    )
    assert wrong_order.status_code == 422
    too_early = await client.post(
        f"{API}/patents/{created['id']}/payments", json={"first_year": 11, "paid_on": "2026-10-01"}, headers=attorney
    )
    assert too_early.status_code == 422
    clock.current = clock.current.replace(year=2029, month=6, day=1)
    regular = await ok(
        client.post(
            f"{API}/patents/{created['id']}/payments",
            json={"first_year": 11, "paid_on": "2029-06-01"},
            headers=attorney,
        ),
        201,
    )
    assert regular["fee"]["total"] == 8000 + 8000 + 11000 + 11000 + 14000
    paid_again = await client.post(
        f"{API}/patents/{created['id']}/payments", json={"first_year": 11, "paid_on": "2029-06-01"}, headers=attorney
    )
    assert paid_again.status_code == 422


async def test_patent_grace_payment_and_validation(client: AsyncClient, attorney, clock):
    owner = await party(client, attorney)
    created = await patent(client, attorney, owner["id"], filing_date="2021-08-01", grant_date="2023-01-10")
    clock.current = clock.current.replace(year=2026, month=10, day=16)
    graced = await ok(
        client.post(
            f"{API}/patents/{created['id']}/payments", json={"first_year": 6, "paid_on": "2026-10-16"}, headers=attorney
        ),
        201,
    )
    assert graced["payment"]["grace"]
    assert graced["fee"]["total"] == 34500
    future = await client.post(
        f"{API}/patents/{created['id']}/payments", json={"first_year": 11, "paid_on": "2027-10-16"}, headers=attorney
    )
    assert future.status_code == 422
    not_restorable = await client.post(
        f"{API}/patents/{created['id']}/payments",
        json={"first_year": 11, "paid_on": "2026-10-16", "restoration": True},
        headers=attorney,
    )
    assert not_restorable.status_code == 422
    application = await ok(
        client.post(
            f"{API}/patents",
            json={"owner_id": owner["id"], "title": "Заявка", "kind": "UTILITY_MODEL", "filing_date": "2025-01-01"},
            headers=attorney,
        ),
        201,
    )
    assert (
        await client.post(
            f"{API}/patents/{application['id']}/payments",
            json={"first_year": 6, "paid_on": "2026-10-16"},
            headers=attorney,
        )
    ).status_code == 422
    bad = [
        {"filing_date": "2027-01-01"},
        {"grant_date": "2019-01-01"},
        {"patent_number": None},
        {"paid_through_year": 7},
        {"kind": "UTILITY_MODEL", "design_renewals": 1},
    ]
    for extra in bad:
        body = {
            "owner_id": owner["id"],
            "title": "X",
            "kind": "INVENTION",
            "filing_date": "2020-05-05",
            "patent_number": "9999002",
            "grant_date": "2022-03-01",
            **extra,
        }
        assert (await client.post(f"{API}/patents", json=body, headers=attorney)).status_code == 422, extra
    design = await patent(
        client,
        attorney,
        owner["id"],
        kind="INDUSTRIAL_DESIGN",
        filing_date="2015-01-01",
        design_renewals=1,
        paid_through_year=10,
    )
    unknown_period = await client.post(
        f"{API}/patents/{design['id']}/payments", json={"first_year": 11, "paid_on": "2026-10-16"}, headers=attorney
    )
    assert unknown_period.status_code == 422


async def license_body(licensor: str, licensee: str, mark_id: str, **extra):
    return {
        "licensor_id": licensor,
        "licensee_id": licensee,
        "trademark_ids": [mark_id],
        "concluded_on": "2026-09-01",
        "territory": "Российская Федерация",
        "ends_on": "2029-09-01",
        "methods_of_use": ["на товарах и этикетках"],
        "licensed_classes": [3],
        "quality_control": True,
        **extra,
    }


async def test_license_review_create_register(client: AsyncClient, attorney, paralegal):
    licensor = await party(client, attorney)
    licensee = await party(client, attorney, "ООО «Василёк-Тест»")
    mark = await registered_mark(
        client, attorney, licensor["id"], filing_date="2018-10-20", registration_date="2019-05-01"
    )
    body = await license_body(licensor["id"], licensee["id"], mark["id"])
    review = await ok(client.post(f"{API}/licenses/check", json=body, headers=paralegal))
    assert review["concluded"]
    assert review["registration_fee"]["total"] == 15000
    created = await ok(client.post(f"{API}/licenses", json=body, headers=paralegal), 201)
    assert created["license"]["status"] == "SIGNED"
    lic_id = created["license"]["id"]
    assert (
        await client.post(
            f"{API}/licenses/{lic_id}/registration",
            json={"registration_number": "РД9000001", "registered_on": "2026-10-01"},
            headers=paralegal,
        )
    ).status_code == 403
    early = await client.post(
        f"{API}/licenses/{lic_id}/registration",
        json={"registration_number": "РД9000001", "registered_on": "2026-08-01"},
        headers=attorney,
    )
    assert early.status_code == 422
    registered = await ok(
        client.post(
            f"{API}/licenses/{lic_id}/registration",
            json={"registration_number": "РД9000001", "registered_on": "2026-10-01"},
            headers=attorney,
        )
    )
    assert registered["status"] == "REGISTERED"
    deadlines = await ok(client.get(f"{API}/deadlines", params={"subject_id": lic_id}, headers=attorney))
    assert deadlines[0]["kind"] == "LICENSE_EXPIRY"
    assert len(await ok(client.get(f"{API}/licenses", headers=attorney))) == 1
    assert (await ok(client.get(f"{API}/licenses/{lic_id}", headers=attorney)))["registration_number"] == "РД9000001"
    assert len(await ok(client.get(f"{API}/trademarks/{mark['id']}/licenses", headers=attorney))) == 1
    terminated = await ok(
        client.post(f"{API}/licenses/{lic_id}/termination", json={"reason": "соглашение сторон"}, headers=attorney)
    )
    assert terminated["status"] == "TERMINATED"
    assert await ok(client.get(f"{API}/deadlines", params={"subject_id": lic_id}, headers=attorney)) == []
    assert (
        await client.post(f"{API}/licenses/{lic_id}/termination", json={"reason": "x"}, headers=attorney)
    ).status_code == 409


async def test_license_blockers_and_validation(client: AsyncClient, attorney):
    licensor = await party(client, attorney)
    licensee = await party(client, attorney, "ООО «Василёк-Тест»")
    mark = await registered_mark(
        client, attorney, licensor["id"], filing_date="2018-10-20", registration_date="2019-05-01"
    )
    body = await license_body(licensor["id"], licensee["id"], mark["id"], licensed_classes=[9], methods_of_use=[])
    created = await ok(client.post(f"{API}/licenses", json=body, headers=attorney), 201)
    assert created["license"]["status"] == "DRAFT"
    codes = {f["code"] for f in created["review"]["findings"]}
    assert {"GOODS_OUTSIDE_REGISTRATION", "NO_METHODS"} <= codes
    draft = await client.post(
        f"{API}/licenses/{created['license']['id']}/registration",
        json={"registration_number": "X", "registered_on": "2026-10-01"},
        headers=attorney,
    )
    assert draft.status_code == 409
    same = await client.post(
        f"{API}/licenses/check", json=await license_body(licensor["id"], licensor["id"], mark["id"]), headers=attorney
    )
    assert same.status_code == 422
    not_owner = await client.post(
        f"{API}/licenses/check", json=await license_body(licensee["id"], licensor["id"], mark["id"]), headers=attorney
    )
    assert not_owner.status_code == 422
    filed = await ok(
        client.post(
            f"{API}/trademarks",
            json={
                "owner_id": licensor["id"],
                "designation": "Заявка",
                "classes": [{"number": 3}],
                "filing_date": "2026-01-01",
            },
            headers=attorney,
        ),
        201,
    )
    unregistered = await client.post(
        f"{API}/licenses/check", json=await license_body(licensor["id"], licensee["id"], filed["id"]), headers=attorney
    )
    assert unregistered.status_code == 422
    app = await ok(
        client.post(
            f"{API}/patents",
            json={"owner_id": licensor["id"], "title": "Заявка", "kind": "INVENTION", "filing_date": "2025-01-01"},
            headers=attorney,
        ),
        201,
    )
    pending = await client.post(
        f"{API}/licenses/check",
        json=await license_body(licensor["id"], licensee["id"], mark["id"], patent_ids=[app["id"]]),
        headers=attorney,
    )
    assert pending.status_code == 422


async def test_license_with_patent(client: AsyncClient, attorney):
    licensor = await party(client, attorney)
    licensee = await party(client, attorney, "ООО «Василёк-Тест»")
    granted = await patent(client, attorney, licensor["id"], paid_through_year=10)
    body = {
        "licensor_id": licensor["id"],
        "licensee_id": licensee["id"],
        "patent_ids": [granted["id"]],
        "concluded_on": "2026-09-01",
        "methods_of_use": ["изготовление"],
        "royalty": "PERCENT",
    }
    review = await ok(client.post(f"{API}/licenses/check", json=body, headers=attorney))
    assert review["registration_fee"]["lines"][0]["code"] == "3.1"
    assert review["effective_end"] == "2031-09-01"
