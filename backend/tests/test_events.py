import asyncio
from datetime import UTC, datetime, timedelta

from tests.conftest import auth_headers, bulk_headers

API = "/api/v1"
PARIS = {"latitude": 48.8966, "longitude": 2.3185}  # 42 Paris


async def _me(client, headers) -> str:
    return (await client.get(f"{API}/me", headers=headers)).json()["id"]


async def _event(client, headers, **fields) -> dict:
    body = {"name": "Party"} | fields
    r = await client.post(f"{API}/events", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _suggest(client, headers, event_id, track_id, **pos):
    return await client.post(
        f"{API}/events/{event_id}/tracks", json={"track_id": track_id} | pos, headers=headers
    )


async def test_public_event_suggest_vote_and_order(client):
    owner = await auth_headers(client, "owner@example.com", "Owner")
    guest = await auth_headers(client, "guest@example.com", "Guest")
    event = await _event(client, owner)
    assert event["visibility"] == "public" and event["vote_license"] == "everyone"

    a = (await _suggest(client, owner, event["id"], 1)).json()["track"]
    b = (await _suggest(client, guest, event["id"], 2)).json()["track"]
    # Suggesting an already queued track is a vote, not a duplicate.
    again = (await _suggest(client, guest, event["id"], 1)).json()
    assert again["track"]["id"] == a["id"] and again["track"]["score"] == 2

    queue = (await client.get(f"{API}/events/{event['id']}/queue", headers=guest)).json()
    assert [t["id"] for t in queue["tracks"]] == [a["id"], b["id"]]
    assert all(t["voted_by_me"] for t in queue["tracks"])

    # Voting twice changes nothing; un-voting works.
    r = await client.post(
        f"{API}/events/{event['id']}/tracks/{a['id']}/vote", json={}, headers=guest
    )
    assert r.json()["changed"] is False and r.json()["track"]["score"] == 2
    r = await client.delete(f"{API}/events/{event['id']}/tracks/{a['id']}/vote", headers=guest)
    assert r.json()["track"]["score"] == 1


async def test_private_event_hidden_from_strangers(client):
    owner = await auth_headers(client, "owner@example.com")
    friend = await auth_headers(client, "friend@example.com")
    stranger = await auth_headers(client, "stranger@example.com")
    event = await _event(client, owner, visibility="private")

    assert (await client.get(f"{API}/events/{event['id']}", headers=stranger)).status_code == 404
    listed = (await client.get(f"{API}/events", headers=stranger)).json()
    assert event["id"] not in [e["id"] for e in listed]
    assert (await _suggest(client, stranger, event["id"], 1)).status_code == 404

    r = await client.post(
        f"{API}/events/{event['id']}/members",
        json={"user_id": await _me(client, friend)},
        headers=owner,
    )
    assert r.status_code == 201
    invited = (await client.get(f"{API}/events?scope=invited", headers=friend)).json()
    assert [e["id"] for e in invited] == [event["id"]]
    assert (await _suggest(client, friend, event["id"], 1)).status_code == 201


async def test_invited_license_public_event(client):
    owner = await auth_headers(client, "owner@example.com")
    viewer = await auth_headers(client, "viewer@example.com")
    event = await _event(client, owner, vote_license="invited")
    assert (
        await client.get(f"{API}/events/{event['id']}/queue", headers=viewer)
    ).status_code == 200
    r = await _suggest(client, viewer, event["id"], 3)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "vote_not_allowed"


async def test_geo_time_license(client):
    owner = await auth_headers(client, "owner@example.com")
    voter = await auth_headers(client, "voter@example.com")
    now = datetime.now(UTC)
    bad = await client.post(
        f"{API}/events", json={"name": "x", "vote_license": "geo_time"}, headers=owner
    )
    assert bad.status_code == 422

    event = await _event(
        client,
        owner,
        vote_license="geo_time",
        radius_m=200,
        vote_starts_at=(now - timedelta(hours=1)).isoformat(),
        vote_ends_at=(now + timedelta(hours=1)).isoformat(),
        **PARIS,
    )
    assert (await _suggest(client, voter, event["id"], 1)).status_code == 403  # no location
    far = await _suggest(client, voter, event["id"], 1, latitude=45.75, longitude=4.85)  # Lyon
    assert far.status_code == 403
    near = await _suggest(client, voter, event["id"], 1, latitude=48.8970, longitude=2.3190)
    assert near.status_code == 201

    # Outside the time window
    await client.patch(
        f"{API}/events/{event['id']}",
        json={
            "vote_ends_at": (now - timedelta(minutes=1)).isoformat(),
            "vote_starts_at": (now - timedelta(hours=2)).isoformat(),
        },
        headers=owner,
    )
    late = await _suggest(client, voter, event["id"], 2, latitude=48.8970, longitude=2.3190)
    assert late.status_code == 403 and "over" in late.json()["detail"]["message"]


async def test_next_track_plays_most_voted_and_rejects_stale_skip(client):
    owner = await auth_headers(client, "owner@example.com")
    guest = await auth_headers(client, "guest@example.com")
    event = await _event(client, owner)
    low = (await _suggest(client, owner, event["id"], 1)).json()["track"]
    high = (await _suggest(client, guest, event["id"], 2)).json()["track"]
    await client.post(
        f"{API}/events/{event['id']}/tracks/{high['id']}/vote", json={}, headers=owner
    )

    assert (
        await client.post(
            f"{API}/events/{event['id']}/next", json={"expected_current_id": None}, headers=guest
        )
    ).status_code == 403

    q = (
        await client.post(
            f"{API}/events/{event['id']}/next", json={"expected_current_id": None}, headers=owner
        )
    ).json()
    assert q["now_playing"]["id"] == high["id"] and [t["id"] for t in q["tracks"]] == [low["id"]]

    # A second client that did not see the change cannot skip twice.
    stale = await client.post(
        f"{API}/events/{event['id']}/next", json={"expected_current_id": None}, headers=owner
    )
    assert stale.status_code == 409

    # Voting for the playing track is refused.
    r = await client.post(
        f"{API}/events/{event['id']}/tracks/{high['id']}/vote", json={}, headers=guest
    )
    assert r.status_code == 409


async def test_concurrent_votes_are_all_counted_once(client):
    owner = await auth_headers(client, "owner@example.com")
    event = await _event(client, owner)
    track = (await _suggest(client, owner, event["id"], 7)).json()["track"]

    voters = await bulk_headers("v", 25)

    url = f"{API}/events/{event['id']}/tracks/{track['id']}/vote"
    # 25 different users + the same user 10 times, all at once.
    results = await asyncio.gather(
        *[client.post(url, json={}, headers=h) for h in voters],
        *[client.post(url, json={}, headers=voters[0]) for _ in range(10)],
    )
    assert all(r.status_code == 200 for r in results)
    queue = (await client.get(f"{API}/events/{event['id']}/queue", headers=owner)).json()
    assert queue["tracks"][0]["score"] == 26  # owner's suggestion + 25 distinct voters


async def test_concurrent_suggestions_of_same_track_collapse(client):
    owner = await auth_headers(client, "owner@example.com")
    event = await _event(client, owner)
    users = await bulk_headers("s", 10)
    results = await asyncio.gather(*[_suggest(client, h, event["id"], 9) for h in users])
    assert all(r.status_code == 201 for r in results)
    queue = (await client.get(f"{API}/events/{event['id']}/queue", headers=owner)).json()
    assert len(queue["tracks"]) == 1 and queue["tracks"][0]["score"] == 10


def test_suggest_upsert_targets_the_partial_index_with_a_literal_predicate():
    """Regression: a bound parameter in ON CONFLICT ... WHERE breaks under generic plans."""
    import uuid

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.dialects.postgresql import insert

    from app.api.v1.events import QUEUED_ONLY
    from app.models import EventTrack

    stmt = (
        insert(EventTrack)
        .values(id=uuid.uuid4(), event_id=uuid.uuid4(), track_id=1, title="t", artist="a")
        .on_conflict_do_nothing(index_elements=["event_id", "track_id"], index_where=QUEUED_ONLY)
    )
    sql = str(stmt.compile(dialect=postgresql.asyncpg.dialect()))
    assert "WHERE status = 'queued' DO NOTHING" in sql
