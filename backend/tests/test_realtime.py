import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from tests.conftest import DEVICE_HEADERS, create_user

API = "/api/v1"


def _login(tc: TestClient, email: str) -> tuple[str, str]:
    data = tc.post(f"{API}/auth/login", json={"email": email, "password": "Password1"}).json()
    return data["access_token"], data["user"]["id"]


async def test_websocket_pushes_friend_request_to_recipient_only():
    await create_user("alice@example.com", name="Alice")
    await create_user("bob@example.com", name="Bob")
    with TestClient(app, headers=DEVICE_HEADERS) as tc:
        alice_token, alice_id = _login(tc, "alice@example.com")
        bob_token, bob_id = _login(tc, "bob@example.com")

        with tc.websocket_connect(f"{API}/ws?token={bob_token}") as ws:
            ws.send_json({"action": "subscribe", "channel": f"user:{alice_id}"})
            assert ws.receive_json()["data"]["code"] == "forbidden"

            ws.send_json({"action": "subscribe", "channel": f"user:{bob_id}"})
            assert ws.receive_json() == {"type": "subscribed", "channel": f"user:{bob_id}"}

            r = tc.post(
                f"{API}/friends/requests",
                json={"user_id": bob_id},
                headers={"Authorization": f"Bearer {alice_token}"},
            )
            assert r.status_code == 201
            message = ws.receive_json()
            assert message["type"] == "friend.request"
            assert message["data"]["user"]["display_name"] == "Alice"

            ws.send_json({"action": "ping"})
            assert ws.receive_json() == {"type": "pong"}


async def test_websocket_rejects_bad_token():
    with TestClient(app) as tc:
        with tc.websocket_connect(f"{API}/ws?token=nope") as ws:
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 4401


async def test_music_search_proxy(client):
    from tests.conftest import auth_headers

    headers = await auth_headers(client, "alice@example.com")
    r = await client.get(f"{API}/music/search", params={"q": "song 1"}, headers=headers)
    assert r.status_code == 200 and r.json()[0]["title"].startswith("Song 1")
    assert (await client.get(f"{API}/music/tracks/999", headers=headers)).status_code == 404


async def test_playlist_and_event_changes_are_pushed():
    await create_user("alice@example.com", name="Alice")
    await create_user("bob@example.com", name="Bob")
    with TestClient(app, headers=DEVICE_HEADERS) as tc:
        alice_token, _ = _login(tc, "alice@example.com")
        bob_token, _ = _login(tc, "bob@example.com")
        alice = {"Authorization": f"Bearer {alice_token}"}
        playlist = tc.post(f"{API}/playlists", json={"name": "Live"}, headers=alice).json()
        private = tc.post(
            f"{API}/playlists", json={"name": "Secret", "visibility": "private"}, headers=alice
        ).json()
        event = tc.post(f"{API}/events", json={"name": "Party"}, headers=alice).json()

        with tc.websocket_connect(f"{API}/ws?token={bob_token}") as ws:
            ws.send_json({"action": "subscribe", "channel": f"playlist:{private['id']}"})
            assert ws.receive_json()["data"]["code"] == "forbidden"
            for channel in (f"playlist:{playlist['id']}", f"event:{event['id']}"):
                ws.send_json({"action": "subscribe", "channel": channel})
                assert ws.receive_json()["type"] == "subscribed"

            tc.post(f"{API}/playlists/{playlist['id']}/items", json={"track_id": 3}, headers=alice)
            op = ws.receive_json()
            assert op["type"] == "playlist.op"
            assert op["data"]["kind"] == "add" and op["data"]["version"] == 1

            tc.post(f"{API}/events/{event['id']}/tracks", json={"track_id": 4}, headers=alice)
            queue = ws.receive_json()
            assert queue["type"] == "event.queue"
            assert queue["data"]["tracks"][0]["score"] == 1
