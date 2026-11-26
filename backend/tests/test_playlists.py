import asyncio

from tests.conftest import auth_headers, bulk_headers

API = "/api/v1"


async def _me(client, headers) -> str:
    return (await client.get(f"{API}/me", headers=headers)).json()["id"]


async def _playlist(client, headers, **fields) -> dict:
    r = await client.post(f"{API}/playlists", json={"name": "Road trip"} | fields, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _add(client, headers, pid, track_id, **where) -> dict:
    r = await client.post(
        f"{API}/playlists/{pid}/items", json={"track_id": track_id} | where, headers=headers
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _titles(client, headers, pid) -> list[str]:
    data = (await client.get(f"{API}/playlists/{pid}", headers=headers)).json()
    return [i["title"] for i in data["items"]]


async def test_add_move_remove_and_versions(client):
    owner = await auth_headers(client, "owner@example.com")
    pl = await _playlist(client, owner)
    a = await _add(client, owner, pl["id"], 1)
    b = await _add(client, owner, pl["id"], 2)
    c = await _add(client, owner, pl["id"], 3)
    first = await _add(client, owner, pl["id"], 4, at_start=True)
    mid = await _add(client, owner, pl["id"], 5, after_item_id=a["item_id"])
    assert await _titles(client, owner, pl["id"]) == [
        "Song 4",
        "Song 1",
        "Song 5",
        "Song 2",
        "Song 3",
    ]
    assert mid["version"] == 5

    r = await client.post(
        f"{API}/playlists/{pl['id']}/items/{c['item_id']}/move",
        json={"after_item_id": None},
        headers=owner,
    )
    assert r.status_code == 200 and r.json()["kind"] == "move"
    r = await client.post(
        f"{API}/playlists/{pl['id']}/items/{first['item_id']}/move",
        json={"after_item_id": b["item_id"]},
        headers=owner,
    )
    assert await _titles(client, owner, pl["id"]) == [
        "Song 3",
        "Song 1",
        "Song 5",
        "Song 2",
        "Song 4",
    ]

    r = await client.delete(f"{API}/playlists/{pl['id']}/items/{mid['item_id']}", headers=owner)
    assert r.json() == {"version": 8, "kind": "remove", "item_id": mid["item_id"], "item": None}
    # Moving a removed item, or after a removed item: explicit conflict.
    gone = await client.post(
        f"{API}/playlists/{pl['id']}/items/{mid['item_id']}/move",
        json={"after_item_id": None},
        headers=owner,
    )
    assert gone.status_code == 409 and gone.json()["detail"]["code"] == "item_gone"
    anchor = await client.post(
        f"{API}/playlists/{pl['id']}/items/{a['item_id']}/move",
        json={"after_item_id": mid["item_id"]},
        headers=owner,
    )
    assert anchor.json()["detail"]["code"] == "anchor_gone"


async def test_visibility_and_edit_license(client):
    owner = await auth_headers(client, "owner@example.com")
    friend = await auth_headers(client, "friend@example.com")
    other = await auth_headers(client, "other@example.com")

    private = await _playlist(client, owner, visibility="private")
    assert (await client.get(f"{API}/playlists/{private['id']}", headers=other)).status_code == 404
    await client.post(
        f"{API}/playlists/{private['id']}/members",
        json={"user_id": await _me(client, friend)},
        headers=owner,
    )
    assert (await client.get(f"{API}/playlists/{private['id']}", headers=friend)).status_code == 200
    await _add(client, friend, private["id"], 1)

    restricted = await _playlist(client, owner, edit_license="invited")
    view = await client.get(f"{API}/playlists/{restricted['id']}", headers=other)
    assert view.status_code == 200 and view.json()["can_edit"] is False
    denied = await client.post(
        f"{API}/playlists/{restricted['id']}/items", json={"track_id": 1}, headers=other
    )
    assert denied.status_code == 403

    open_pl = await _playlist(client, owner)
    await _add(client, other, open_pl["id"], 2)  # default: everyone can edit

    shared = (await client.get(f"{API}/playlists?scope=shared", headers=friend)).json()
    assert [p["id"] for p in shared] == [private["id"]]


async def test_concurrent_moves_of_the_same_track_converge(client):
    owner = await auth_headers(client, "owner@example.com")
    editors = await bulk_headers("ed", 8)
    pl = await _playlist(client, owner)
    items = [await _add(client, owner, pl["id"], i) for i in range(1, 11)]
    target = items[0]["item_id"]

    # 8 users move the same track to 8 different places at the same moment.
    moves = [
        client.post(
            f"{API}/playlists/{pl['id']}/items/{target}/move",
            json={"after_item_id": items[i + 1]["item_id"]},
            headers=h,
        )
        for i, h in enumerate(editors)
    ]
    results = await asyncio.gather(*moves)
    assert all(r.status_code == 200 for r in results)
    versions = sorted(r.json()["version"] for r in results)
    assert versions == list(range(11, 19))  # every move applied, strictly one after another

    # The final state is the one of the last applied move.
    last = max(results, key=lambda r: r.json()["version"]).json()
    data = (await client.get(f"{API}/playlists/{pl['id']}", headers=owner)).json()
    ids = [i["id"] for i in data["items"]]
    assert len(ids) == 10 and len(set(ids)) == 10
    positions = [i["position"] for i in data["items"]]
    assert positions == sorted(positions) and len(set(positions)) == 10
    assert (
        next(i for i in data["items"] if i["id"] == target)["position"] == last["item"]["position"]
    )


async def test_concurrent_moves_of_different_tracks_all_apply(client):
    owner = await auth_headers(client, "owner@example.com")
    editors = await bulk_headers("ed", 5)
    pl = await _playlist(client, owner)
    items = [await _add(client, owner, pl["id"], i) for i in range(1, 11)]
    # Users move tracks 6..10 to the start concurrently.
    results = await asyncio.gather(
        *[
            client.post(
                f"{API}/playlists/{pl['id']}/items/{items[5 + i]['item_id']}/move",
                json={"after_item_id": None},
                headers=h,
            )
            for i, h in enumerate(editors)
        ]
    )
    assert all(r.status_code == 200 for r in results)
    titles = await _titles(client, owner, pl["id"])
    assert sorted(titles[:5]) == sorted(f"Song {i}" for i in range(6, 11))
    assert titles[5:] == [f"Song {i}" for i in range(1, 6)]


async def test_concurrent_adds_at_the_same_place(client):
    owner = await auth_headers(client, "owner@example.com")
    editors = await bulk_headers("ed", 6)
    pl = await _playlist(client, owner)
    anchor = await _add(client, owner, pl["id"], 1)
    await _add(client, owner, pl["id"], 2)
    results = await asyncio.gather(
        *[
            client.post(
                f"{API}/playlists/{pl['id']}/items",
                json={"track_id": 10 + i, "after_item_id": anchor["item_id"]},
                headers=h,
            )
            for i, h in enumerate(editors)
        ]
    )
    assert all(r.status_code == 201 for r in results)
    titles = await _titles(client, owner, pl["id"])
    assert titles[0] == "Song 1" and titles[-1] == "Song 2" and len(titles) == 8
