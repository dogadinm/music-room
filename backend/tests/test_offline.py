import asyncio

from tests.conftest import auth_headers

API = "/api/v1"


async def test_idempotency_key_replays_instead_of_applying_twice(client):
    me = await auth_headers(client, "alice@example.com")
    pl = (await client.post(f"{API}/playlists", json={"name": "Offline"}, headers=me)).json()
    headers = me | {"Idempotency-Key": "op-123"}
    first = await client.post(
        f"{API}/playlists/{pl['id']}/items", json={"track_id": 1}, headers=headers
    )
    again = await client.post(
        f"{API}/playlists/{pl['id']}/items", json={"track_id": 1}, headers=headers
    )
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json() and again.headers["idempotent-replayed"] == "true"
    items = (await client.get(f"{API}/playlists/{pl['id']}", headers=me)).json()["items"]
    assert len(items) == 1

    other = await client.post(f"{API}/playlists", json={"name": "x"}, headers=headers)
    assert other.status_code == 422  # same key on another endpoint


async def test_parallel_replays_apply_once(client):
    me = await auth_headers(client, "alice@example.com")
    pl = (await client.post(f"{API}/playlists", json={"name": "Offline"}, headers=me)).json()
    headers = me | {"Idempotency-Key": "op-par"}
    results = await asyncio.gather(
        *[
            client.post(f"{API}/playlists/{pl['id']}/items", json={"track_id": 2}, headers=headers)
            for _ in range(5)
        ]
    )
    assert sorted(r.status_code for r in results).count(201) >= 1
    assert all(r.status_code in (201, 409) for r in results)
    items = (await client.get(f"{API}/playlists/{pl['id']}", headers=me)).json()["items"]
    assert len(items) == 1


async def test_sync_returns_changes_and_access_list(client):
    alice = await auth_headers(client, "alice@example.com")
    bob = await auth_headers(client, "bob@example.com")
    bob_id = (await client.get(f"{API}/me", headers=bob)).json()["id"]
    p1 = (await client.post(f"{API}/playlists", json={"name": "One"}, headers=alice)).json()
    p2 = (await client.post(f"{API}/playlists", json={"name": "Two"}, headers=alice)).json()

    full = (await client.get(f"{API}/sync", headers=alice)).json()
    assert full["full"] and {p["id"] for p in full["playlists"]} == {p1["id"], p2["id"]}
    cursor = full["server_time"]

    nothing = (await client.get(f"{API}/sync", params={"since": cursor}, headers=alice)).json()
    assert nothing["playlists"] == [] and set(nothing["playlist_ids"]) == {p1["id"], p2["id"]}

    await client.post(f"{API}/playlists/{p1['id']}/items", json={"track_id": 3}, headers=alice)
    await client.delete(f"{API}/playlists/{p2['id']}", headers=alice)
    await client.post(
        f"{API}/playlists/{p1['id']}/members", json={"user_id": bob_id}, headers=alice
    )

    delta = (await client.get(f"{API}/sync", params={"since": cursor}, headers=alice)).json()
    assert [p["id"] for p in delta["playlists"]] == [p1["id"]]
    assert delta["playlists"][0]["items"][0]["title"] == "Song 3"
    assert delta["playlist_ids"] == [p1["id"]]  # p2 gone -> the app drops it

    # Bob was invited after his last sync: the playlist shows up for him.
    bob_delta = (await client.get(f"{API}/sync", params={"since": cursor}, headers=bob)).json()
    assert [p["id"] for p in bob_delta["playlists"]] == [p1["id"]]
