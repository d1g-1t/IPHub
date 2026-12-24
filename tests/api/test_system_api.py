from httpx import AsyncClient

from tests.api.helpers import API, ok


async def test_health(client: AsyncClient):
    assert (await ok(client.get(f"{API}/health"))) == {"status": "ok"}


async def test_login_errors_and_me(client: AsyncClient, admin, viewer):
    bad = await client.post(f"{API}/auth/login", json={"email": "a-admin@example.test", "password": "wrong-password"})
    assert bad.status_code == 401
    assert bad.json()["code"] == "auth_error"
    me = await ok(client.get(f"{API}/auth/me", headers=viewer))
    assert me["role"] == "VIEWER"
    assert (await client.get(f"{API}/auth/me")).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers={"Authorization": "Bearer junk"})).status_code == 401


async def test_users_admin_only(client: AsyncClient, admin, attorney):
    body = {"email": "new@example.com", "password": "long-enough-password", "role": "PARALEGAL"}
    assert (await client.post(f"{API}/users", json=body, headers=attorney)).status_code == 403
    created = await ok(client.post(f"{API}/users", json=body, headers=admin), 201)
    assert created["role"] == "PARALEGAL"
    duplicate = await client.post(f"{API}/users", json=body, headers=admin)
    assert duplicate.status_code == 409
    users = await ok(client.get(f"{API}/users", headers=admin))
    assert len(users) == 5


async def test_calendar(client: AsyncClient):
    cal = await ok(client.get(f"{API}/reference/calendar/2027"))
    assert "2027-11-05" in cal["non_working_days"]
    assert not cal["provisional"]
    future = await ok(client.get(f"{API}/reference/calendar/2031"))
    assert future["provisional"]


async def test_audit_visible_to_admin(client: AsyncClient, admin, viewer):
    await client.post(
        f"{API}/users",
        json={"email": "x@example.com", "password": "long-enough-password", "role": "VIEWER"},
        headers=admin,
    )
    events = await ok(client.get(f"{API}/audit", headers=admin))
    assert events[0]["event_type"] == "user.created"
    assert (await client.get(f"{API}/audit", headers=viewer)).status_code == 403
