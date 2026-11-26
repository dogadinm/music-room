from app.core.config import settings
from tests.conftest import auth_headers

API = "/api/v1"


async def test_beacon_announces_public_event(client):
    owner = await auth_headers(client, "owner@example.com", "Owner")
    passerby = await auth_headers(client, "passerby@example.com")
    event = (
        await client.post(
            f"{API}/events",
            json={
                "name": "Rooftop",
                "address": "96 bd Bessières, 5th floor",
                "genres": ["house", "disco"],
                "latitude": 48.8966,
                "longitude": 2.3185,
            },
            headers=owner,
        )
    ).json()
    assert (
        await client.post(f"{API}/events/{event['id']}/beacon", headers=passerby)
    ).status_code == 403
    beacon = (await client.post(f"{API}/events/{event['id']}/beacon", headers=owner)).json()
    assert beacon["uuid"] == settings.beacon_uuid
    again = (await client.post(f"{API}/events/{event['id']}/beacon", headers=owner)).json()
    assert again == beacon  # stable

    found = await client.get(
        f"{API}/beacons/resolve",
        params={"uuid": beacon["uuid"], "major": beacon["major"], "minor": beacon["minor"]},
        headers=passerby,
    )
    assert found.status_code == 200
    data = found.json()
    assert data["name"] == "Rooftop" and data["genres"] == ["house", "disco"]
    assert data["address"].startswith("96 bd")

    wrong = await client.get(
        f"{API}/beacons/resolve",
        params={"uuid": "00000000-0000-0000-0000-000000000000", "major": 1, "minor": 1},
        headers=passerby,
    )
    assert wrong.status_code == 404


async def test_private_event_beacon_is_not_revealed(client):
    owner = await auth_headers(client, "owner@example.com")
    stranger = await auth_headers(client, "stranger@example.com")
    event = (
        await client.post(
            f"{API}/events", json={"name": "Secret", "visibility": "private"}, headers=owner
        )
    ).json()
    beacon = (await client.post(f"{API}/events/{event['id']}/beacon", headers=owner)).json()
    r = await client.get(
        f"{API}/beacons/resolve",
        params={"uuid": beacon["uuid"], "major": beacon["major"], "minor": beacon["minor"]},
        headers=stranger,
    )
    assert r.status_code == 404


async def test_nearby_events(client):
    owner = await auth_headers(client, "owner@example.com")
    me = await auth_headers(client, "me@example.com")
    await client.put(f"{API}/me/subscription", json={"plan": "premium"}, headers=owner)
    for name, lat, lon in [("Near", 48.8970, 2.3190), ("Far", 45.75, 4.85), ("NoGeo", None, None)]:
        await client.post(
            f"{API}/events",
            json={"name": name, "latitude": lat, "longitude": lon},
            headers=owner,
        )
    await client.post(
        f"{API}/events",
        json={
            "name": "PrivateNear",
            "visibility": "private",
            "latitude": 48.8967,
            "longitude": 2.3186,
        },
        headers=owner,
    )
    r = await client.get(
        f"{API}/nearby/events",
        params={"latitude": 48.8966, "longitude": 2.3185, "radius_m": 1000},
        headers=me,
    )
    assert [e["name"] for e in r.json()] == ["Near"]
    assert r.json()[0]["distance_m"] < 100
