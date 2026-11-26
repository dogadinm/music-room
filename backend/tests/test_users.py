from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import ActionLog
from tests.conftest import auth_headers

API = "/api/v1"


async def _befriend(client, a: dict, b: dict, b_id: str) -> None:
    r = await client.post(f"{API}/friends/requests", json={"user_id": b_id}, headers=a)
    assert r.status_code == 201
    req = (await client.get(f"{API}/friends/requests", headers=b)).json()["incoming"][0]
    r = await client.post(f"{API}/friends/requests/{req['id']}/accept", headers=b)
    assert r.status_code == 200


async def test_profile_sections_and_visibility(client):
    alice = await auth_headers(client, "alice@example.com", "Alice")
    bob = await auth_headers(client, "bob@example.com", "Bob")
    carol = await auth_headers(client, "carol@example.com", "Carol")

    r = await client.patch(
        f"{API}/me/profile",
        headers=alice,
        json={
            "public_info": {"bio": "DJ", "city": "Paris"},
            "friends_info": {"real_name": "Alice Martin", "birthday": "1999-04-02"},
            "private_info": {"phone": "+33600000000"},
            "music_preferences": {"genres": ["house", "jazz"]},
        },
    )
    assert r.status_code == 200
    assert r.json()["private_info"]["phone"] == "+33600000000"

    alice_id = (await client.get(f"{API}/me", headers=alice)).json()["id"]
    bob_id = (await client.get(f"{API}/me", headers=bob)).json()["id"]
    await _befriend(client, alice, bob, bob_id)

    as_friend = (await client.get(f"{API}/users/{alice_id}", headers=bob)).json()
    assert as_friend["relation"] == "friend"
    assert as_friend["friends_info"]["real_name"] == "Alice Martin"
    assert as_friend["private_info"] is None

    as_stranger = (await client.get(f"{API}/users/{alice_id}", headers=carol)).json()
    assert as_stranger["relation"] == "none"
    assert as_stranger["public_info"]["bio"] == "DJ"
    assert as_stranger["music_preferences"]["genres"] == ["house", "jazz"]
    assert as_stranger["friends_info"] is None and as_stranger["private_info"] is None

    as_self = (await client.get(f"{API}/users/{alice_id}", headers=alice)).json()
    assert as_self["private_info"]["phone"] == "+33600000000"


async def test_profile_rejects_unknown_fields(client):
    alice = await auth_headers(client, "alice@example.com")
    r = await client.patch(f"{API}/me/profile", headers=alice, json={"public_info": {"x": 1}})
    assert r.status_code == 422


async def test_friend_requests_flow(client):
    alice = await auth_headers(client, "alice@example.com", "Alice")
    bob = await auth_headers(client, "bob@example.com", "Bob")
    bob_id = (await client.get(f"{API}/me", headers=bob)).json()["id"]
    alice_id = (await client.get(f"{API}/me", headers=alice)).json()["id"]

    found = (await client.get(f"{API}/users", params={"q": "bo"}, headers=alice)).json()
    assert [u["display_name"] for u in found] == ["Bob"]

    r = await client.post(f"{API}/friends/requests", json={"user_id": bob_id}, headers=alice)
    assert r.status_code == 201
    dup = await client.post(f"{API}/friends/requests", json={"user_id": bob_id}, headers=alice)
    assert dup.status_code == 409

    # Bob asking Alice back accepts the pending request.
    r = await client.post(f"{API}/friends/requests", json={"user_id": alice_id}, headers=bob)
    assert r.status_code == 201
    assert [f["id"] for f in (await client.get(f"{API}/friends", headers=alice)).json()] == [bob_id]

    r = await client.delete(f"{API}/friends/{bob_id}", headers=alice)
    assert r.status_code == 204
    assert (await client.get(f"{API}/friends", headers=bob)).json() == []


async def test_only_recipient_accepts(client):
    alice = await auth_headers(client, "alice@example.com", "Alice")
    bob = await auth_headers(client, "bob@example.com", "Bob")
    bob_id = (await client.get(f"{API}/me", headers=bob)).json()["id"]
    req = (
        await client.post(f"{API}/friends/requests", json={"user_id": bob_id}, headers=alice)
    ).json()
    r = await client.post(f"{API}/friends/requests/{req['id']}/accept", headers=alice)
    assert r.status_code == 403


async def test_devices_are_registered_and_private(client):
    alice = await auth_headers(client, "alice@example.com")
    bob = await auth_headers(client, "bob@example.com")
    devices = (await client.get(f"{API}/devices", headers=alice)).json()
    assert len(devices) == 1 and devices[0]["is_current"] and devices[0]["platform"] == "test"

    r = await client.patch(
        f"{API}/devices/{devices[0]['id']}", json={"name": "Kitchen phone"}, headers=bob
    )
    assert r.status_code == 404
    r = await client.patch(
        f"{API}/devices/{devices[0]['id']}", json={"name": "Kitchen phone"}, headers=alice
    )
    assert r.json()["name"] == "Kitchen phone"


async def test_every_api_call_is_logged_with_client_info(client):
    alice = await auth_headers(client, "alice@example.com")
    await client.get(f"{API}/me", headers=alice)
    r = await client.post(
        f"{API}/logs",
        headers=alice,
        json={"events": [{"action": "screen.open", "details": {"screen": "home"}}]},
    )
    assert r.status_code == 204

    async with SessionLocal() as db:
        rows = (await db.execute(select(ActionLog).order_by(ActionLog.id))).scalars().all()
    actions = [row.action for row in rows]
    assert "auth.login" in actions and "me.get_me" in actions and "client.screen.open" in actions
    me_row = next(r for r in rows if r.action == "me.get_me")
    assert (me_row.platform, me_row.device_model, me_row.app_version) == (
        "test",
        "pytest",
        "0.0.0",
    )
    assert me_row.user_id is not None and me_row.status_code == 200
