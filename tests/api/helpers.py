from typing import Any

from httpx import AsyncClient

from ip_hub.domain.identifiers import complete_inn10, complete_ogrn13

API = "/api/v1"
FAKE_INN = complete_inn10("000000001")
FAKE_OGRN = complete_ogrn13("100000000001")


async def ok(response_coro: Any, status: int = 200) -> Any:
    response = await response_coro
    assert response.status_code == status, response.text
    return response.json()


async def party(
    client: AsyncClient, headers: dict[str, str], name: str = "ООО «Ромашка-Тест»", **extra: Any
) -> dict[str, Any]:
    body = {"name": name, "kind": "LEGAL_ENTITY", **extra}
    return await ok(client.post(f"{API}/parties", json=body, headers=headers), 201)


async def registered_mark(
    client: AsyncClient,
    headers: dict[str, str],
    owner_id: str,
    designation: str = "Лумиора",
    filing_date: str = "2016-10-20",
    registration_date: str = "2018-02-01",
    classes: list[dict[str, int]] | None = None,
) -> dict[str, Any]:
    mark = await ok(
        client.post(
            f"{API}/trademarks",
            json={
                "owner_id": owner_id,
                "designation": designation,
                "classes": classes or [{"number": 3, "items": 4}, {"number": 35, "items": 2}],
                "filing_date": filing_date,
                "application_number": "9016000001",
            },
            headers=headers,
        ),
        201,
    )
    return await ok(
        client.post(
            f"{API}/trademarks/{mark['id']}/registration",
            json={
                "registration_number": "9000001",
                "registration_date": registration_date,
                "publication_date": registration_date,
            },
            headers=headers,
        )
    )
