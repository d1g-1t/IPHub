from httpx import AsyncClient

from tests.api.helpers import API, ok


async def test_trademark_fees(client: AsyncClient):
    body = {"classes": [{"number": 25, "items": 12}, {"number": 35, "items": 1}], "paper": True}
    result = await ok(client.post(f"{API}/calc/trademark-fees", json=body))
    assert result["filing"]["total"] == 5000 + 13000 + 2500 + 1000
    assert result["registration"]["total"] == 21000
    doubled = await ok(client.post(f"{API}/calc/trademark-fees", json={**body, "additional_term": True}))
    assert doubled["filing"]["total"] == 2 * result["filing"]["total"]
    dup = await client.post(f"{API}/calc/trademark-fees", json={"classes": [{"number": 1}, {"number": 1}]})
    assert dup.status_code == 422


async def test_trademark_renewal_phases(client: AsyncClient):
    base = {"expiry": "2026-10-17", "classes": [{"number": 3}]}
    open_ = await ok(client.post(f"{API}/calc/trademark-renewal", json={**base, "filed_on": "2026-10-19"}))
    assert open_["phase"] == "OPEN"
    assert open_["regular"]["ends_on"] == "2026-10-19"
    assert open_["fee"]["total"] == 22000
    grace = await ok(client.post(f"{API}/calc/trademark-renewal", json={**base, "filed_on": "2026-12-01"}))
    assert grace["fee"]["total"] == 25000
    lapsed = await ok(client.post(f"{API}/calc/trademark-renewal", json={**base, "filed_on": "2027-06-01"}))
    assert lapsed["fee"] is None
    assert lapsed["renewed_expiry"] is None


async def test_patent_fees_and_maintenance(client: AsyncClient):
    fees = await ok(client.post(f"{API}/calc/patent-fees", json={"kind": "UTILITY_MODEL", "reduction": "SOLE_AUTHOR"}))
    assert fees["total"] == 500 + 750 + 2500
    schedule = await ok(
        client.post(
            f"{API}/calc/patent-maintenance",
            json={
                "kind": "INVENTION",
                "filing_date": "2020-05-05",
                "on": "2025-06-01",
                "open_license_published_on": "2027-01-01",
            },
        )
    )
    assert schedule["state"]["status"] == "GRACE"
    assert [p["first_year"] for p in schedule["periods"]] == [6, 11, 16]
    assert schedule["periods"][1]["fee"]["total"] == (8000 + 8000 + 11000 + 11000 + 14000) // 2
    bad = await client.post(
        f"{API}/calc/patent-maintenance",
        json={"kind": "UTILITY_MODEL", "filing_date": "2020-05-05", "extension_months": 3},
    )
    assert bad.status_code == 422


async def test_compensation_and_claim(client: AsyncClient):
    comp = await ok(
        client.post(
            f"{API}/calc/compensation",
            json={"method": "FIXED", "infringement_on": "2025-11-01", "objects": 2, "methods_of_use": 2},
        )
    )
    assert comp["maximum"] == "10000000"
    assert comp["infringements"] == 4
    assert comp["warnings"]
    claim = await ok(
        client.post(
            f"{API}/calc/claim-requirement",
            json={
                "holder": "LEGAL_ENTITY",
                "infringer": "ENTREPRENEUR",
                "forum": "ARBITRAZH",
                "remedies": ["COMPENSATION"],
                "claim_sent_on": "2026-09-01",
            },
        )
    )
    assert claim["required"]
    assert claim["earliest_suit"] == "2026-10-02"


async def test_office_action_and_non_use(client: AsyncClient):
    term = await ok(
        client.post(
            f"{API}/calc/office-action-term",
            json={"kind": "REQUEST_FOR_MATERIALS", "sent_on": "2026-02-02", "extension_months": 2},
        )
    )
    assert term["response"]["nominal_end"] == "2026-07-02"
    assert term["extension_fee"]["total"] == 6000
    plain = await ok(
        client.post(f"{API}/calc/office-action-term", json={"kind": "REFUSAL_DECISION", "sent_on": "2026-02-02"})
    )
    assert plain["extension_fee"] is None
    risk = await ok(client.post(f"{API}/calc/non-use", json={"registration_date": "2020-01-10", "on": "2026-01-01"}))
    assert risk["vulnerable_now"]


async def test_similarity(client: AsyncClient):
    result = await ok(
        client.post(
            f"{API}/calc/similarity",
            json={"mark": "Лумиора", "candidate": "LUMIORA", "mark_classes": [3], "candidate_classes": [3]},
        )
    )
    assert result["severity"] == "HIGH"
