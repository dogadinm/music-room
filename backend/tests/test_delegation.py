from datetime import UTC, datetime, timedelta

from starlette.testclient import TestClient

from app.main import app
from tests.conftest import DEVICE_HEADERS, auth_headers, create_user

API = "/api/v1"


async def _setup(client):
    owner = await auth_headers(client, "owner@example.com", "Owner")
    friend = await auth_headers(client, "friend@example.com", "Friend")
    stranger = await auth_headers(client, "stranger@example.com", "Stranger")
    friend_id = (await client.get(f"{API}/me", headers=friend)).json()["id"]
    stranger_id = (await client.get(f"{API}/me", headers=stranger)).json()["id"]
    req = (
        await client.post(f"{API}/friends/requests", json={"user_id": friend_id}, headers=owner)
    ).json()
    await client.post(f"{API}/friends/requests/{req['id']}/accept", headers=friend)
    device_id = (await client.get(f"{API}/devices", headers=owner)).json()[0]["id"]
    return owner, friend, stranger, friend_id, stranger_id, device_id


async def test_delegate_to_friends_only_with_per_device_permissions(client):
    owner, friend, stranger, friend_id, stranger_id, device_id = await _setup(client)
    url = f"{API}/devices/{device_id}/delegations"

    r = await client.post(url, json={"user_id": stranger_id}, headers=owner)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "not_friends"

    r = await client.post(url, json={"user_id": friend_id, "can_volume": False}, headers=owner)
    assert r.status_code == 201
    delegation = r.json()
    assert (await client.post(url, json={"user_id": friend_id}, headers=owner)).status_code == 409

    mine = (await client.get(f"{API}/delegations", headers=friend)).json()
    assert [d["device"]["id"] for d in mine] == [device_id]

    cmd = f"{API}/devices/{device_id}/commands"
    assert (await client.post(cmd, json={"command": "pause"}, headers=friend)).json()["seq"] == 1
    r = await client.post(cmd, json={"command": "volume", "volume": 30}, headers=friend)
    assert r.status_code == 403
    assert (await client.post(cmd, json={"command": "next"}, headers=stranger)).status_code == 404
    assert (await client.post(cmd, json={"command": "next"}, headers=owner)).json()["seq"] == 2

    await client.patch(f"{url}/{delegation['id']}", json={"can_volume": True}, headers=owner)
    r = await client.post(cmd, json={"command": "volume", "volume": 30}, headers=friend)
    assert r.status_code == 202

    # Revoking takes effect immediately.
    await client.delete(f"{url}/{delegation['id']}", headers=owner)
    assert (await client.post(cmd, json={"command": "play"}, headers=friend)).status_code == 404


async def test_expired_license_and_unfriend_stop_control(client):
    owner, friend, _, friend_id, _, device_id = await _setup(client)
    url = f"{API}/devices/{device_id}/delegations"
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    d = (
        await client.post(url, json={"user_id": friend_id, "expires_at": past}, headers=owner)
    ).json()
    cmd = f"{API}/devices/{device_id}/commands"
    assert (await client.post(cmd, json={"command": "play"}, headers=friend)).status_code == 404

    future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    await client.patch(f"{url}/{d['id']}", json={"expires_at": future}, headers=owner)
    assert (await client.post(cmd, json={"command": "play"}, headers=friend)).status_code == 202

    await client.delete(f"{API}/friends/{friend_id}", headers=owner)
    assert (await client.post(cmd, json={"command": "play"}, headers=friend)).status_code == 404


async def test_state_reported_by_device_is_readable_by_delegate(client):
    owner, friend, stranger, friend_id, _, device_id = await _setup(client)
    await client.post(
        f"{API}/devices/{device_id}/delegations", json={"user_id": friend_id}, headers=owner
    )
    state = {
        "is_playing": True,
        "position_ms": 1000,
        "volume": 70,
        "track": {"track_id": 1, "title": "Song 1", "artist": "Artist 1"},
    }
    r = await client.put(f"{API}/devices/{device_id}/state", json=state, headers=owner)
    assert r.status_code == 200
    assert (
        await client.put(f"{API}/devices/{device_id}/state", json=state, headers=friend)
    ).status_code == 404
    got = (await client.get(f"{API}/devices/{device_id}/state", headers=friend)).json()
    assert got["is_playing"] and got["track"]["title"] == "Song 1"
    assert (
        await client.get(f"{API}/devices/{device_id}/state", headers=stranger)
    ).status_code == 404


async def test_device_receives_commands_over_websocket():
    await create_user("owner@example.com", name="Owner")
    await create_user("friend@example.com", name="Friend")
    with TestClient(app, headers=DEVICE_HEADERS) as tc:
        login = lambda e: tc.post(  # noqa: E731
            f"{API}/auth/login", json={"email": e, "password": "Password1"}
        ).json()
        owner, friend = login("owner@example.com"), login("friend@example.com")
        oh = {"Authorization": f"Bearer {owner['access_token']}"}
        fh = {"Authorization": f"Bearer {friend['access_token']}"}
        req = tc.post(f"{API}/friends/requests", json={"user_id": friend["user"]["id"]}, headers=oh)
        tc.post(f"{API}/friends/requests/{req.json()['id']}/accept", headers=fh)
        device_id = tc.get(f"{API}/devices", headers=oh).json()[0]["id"]

        with tc.websocket_connect(f"{API}/ws?token={friend['access_token']}") as ws:
            ws.send_json({"action": "subscribe", "channel": f"device:{device_id}"})
            assert ws.receive_json()["data"]["code"] == "forbidden"  # no license yet

        tc.post(
            f"{API}/devices/{device_id}/delegations",
            json={"user_id": friend["user"]["id"]},
            headers=oh,
        )
        with tc.websocket_connect(f"{API}/ws?token={owner['access_token']}") as ws:
            ws.send_json({"action": "subscribe", "channel": f"device:{device_id}"})
            assert ws.receive_json()["type"] == "subscribed"
            tc.post(f"{API}/devices/{device_id}/commands", json={"command": "next"}, headers=fh)
            message = ws.receive_json()
            assert message["type"] == "device.command"
            assert message["data"]["command"] == "next" and message["data"]["seq"] == 1
            assert message["data"]["from"]["display_name"] == "Friend"
