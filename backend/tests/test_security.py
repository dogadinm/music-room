from tests.conftest import auth_headers

API = "/api/v1"


async def test_security_headers(client):
    r = await client.get(f"{API}/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"


async def test_oversized_body_is_rejected(client):
    headers = await auth_headers(client, "alice@example.com")
    r = await client.patch(
        f"{API}/me/profile",
        content=b'{"display_name": "' + b"x" * 1_100_000 + b'"}',
        headers=headers | {"content-type": "application/json"},
    )
    assert r.status_code == 413


async def test_users_cannot_touch_each_others_data(client):
    alice = await auth_headers(client, "alice@example.com")
    bob = await auth_headers(client, "bob@example.com")
    playlist = (await client.post(f"{API}/playlists", json={"name": "Mine"}, headers=alice)).json()
    event = (await client.post(f"{API}/events", json={"name": "Mine"}, headers=alice)).json()
    alice_device = (await client.get(f"{API}/devices", headers=alice)).json()[0]["id"]

    assert (
        await client.patch(f"{API}/playlists/{playlist['id']}", json={"name": "x"}, headers=bob)
    ).status_code == 403
    assert (await client.delete(f"{API}/events/{event['id']}", headers=bob)).status_code == 403
    assert (await client.delete(f"{API}/devices/{alice_device}", headers=bob)).status_code == 404
    assert (
        await client.post(
            f"{API}/devices/{alice_device}/commands", json={"command": "play"}, headers=bob
        )
    ).status_code == 404
