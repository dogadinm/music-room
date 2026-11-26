from tests.conftest import auth_headers

API = "/api/v1"


async def test_free_plan_limits_and_upgrade(client):
    me = await auth_headers(client, "alice@example.com")
    sub = (await client.get(f"{API}/me/subscription", headers=me)).json()
    assert sub["plan"] == "free" and sub["limits"]["playlists"] == 3

    for i in range(3):
        r = await client.post(f"{API}/playlists", json={"name": f"P{i}"}, headers=me)
        assert r.status_code == 201
    blocked = await client.post(f"{API}/playlists", json={"name": "P3"}, headers=me)
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "premium_required"

    up = await client.put(f"{API}/me/subscription", json={"plan": "premium"}, headers=me)
    assert up.json()["plan"] == "premium" and up.json()["limits"]["playlists"] is None
    assert (await client.get(f"{API}/me", headers=me)).json()["plan"] == "premium"
    r = await client.post(f"{API}/playlists", json={"name": "P3"}, headers=me)
    assert r.status_code == 201

    down = await client.put(f"{API}/me/subscription", json={"plan": "free"}, headers=me)
    assert down.json()["usage"]["playlists"] == 4  # existing content is kept
    r = await client.post(f"{API}/playlists", json={"name": "P4"}, headers=me)
    assert r.status_code == 403


async def test_free_plan_one_delegate_per_device(client):
    owner = await auth_headers(client, "owner@example.com")
    friends = [await auth_headers(client, f"f{i}@example.com") for i in range(2)]
    device = (await client.get(f"{API}/devices", headers=owner)).json()[0]["id"]
    ids = []
    for f in friends:
        uid = (await client.get(f"{API}/me", headers=f)).json()["id"]
        req = (
            await client.post(f"{API}/friends/requests", json={"user_id": uid}, headers=owner)
        ).json()
        await client.post(f"{API}/friends/requests/{req['id']}/accept", headers=f)
        ids.append(uid)
    url = f"{API}/devices/{device}/delegations"
    assert (await client.post(url, json={"user_id": ids[0]}, headers=owner)).status_code == 201
    assert (await client.post(url, json={"user_id": ids[1]}, headers=owner)).status_code == 403
    await client.put(f"{API}/me/subscription", json={"plan": "premium"}, headers=owner)
    assert (await client.post(url, json={"user_id": ids[1]}, headers=owner)).status_code == 201
