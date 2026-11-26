"""Locust scenario: every simulated user uses the three services at once.

    make loadtest                        # web UI on http://localhost:8089
    cd backend && uv run --group load locust -f ../loadtest/locustfile.py --headless \
        -u 500 -r 25 -t 2m --host http://localhost:8000 --csv ../loadtest/results/run
"""

import itertools
import json
import random
from pathlib import Path

from locust import HttpUser, between, task

SEED = json.loads((Path(__file__).resolve().parent / "results" / "seed.json").read_text())
_ids = itertools.count()


class MusicRoomUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self) -> None:
        index = next(_ids) % SEED["users"]
        self.client.headers.update(
            {
                "X-Platform": "locust",
                "X-Device-Model": "load-generator",
                "X-App-Version": "1.0.0",
                "X-Device-Id": f"locust-{index}",
            }
        )
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": f"loadtest{index}@example.com", "password": SEED["password"]},
            name="auth/login",
        )
        response.raise_for_status()
        self.client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        self.event = f"/api/v1/events/{SEED['event_id']}"
        self.playlist = f"/api/v1/playlists/{SEED['playlist_id']}"
        self.queue: list[str] = []
        self.items: list[str] = []

    # --- Music Track Vote ---------------------------------------------------------------

    @task(5)
    def view_queue(self) -> None:
        with self.client.get(f"{self.event}/queue", name="vote/queue", catch_response=True) as r:
            if r.ok:
                self.queue = [t["id"] for t in r.json()["tracks"]]

    @task(3)
    def vote(self) -> None:
        if not self.queue:
            return
        track = random.choice(self.queue)
        with self.client.post(
            f"{self.event}/tracks/{track}/vote", json={}, name="vote/vote", catch_response=True
        ) as r:
            if r.status_code == 409:  # track started playing meanwhile: expected
                r.success()

    @task(1)
    def suggest(self) -> None:
        self.client.post(
            f"{self.event}/tracks",
            json={"track_id": random.choice(SEED["track_ids"])},
            name="vote/suggest",
        )

    # --- Music Playlist Editor ----------------------------------------------------------

    @task(4)
    def view_playlist(self) -> None:
        with self.client.get(self.playlist, name="playlist/get", catch_response=True) as r:
            if r.ok:
                self.items = [i["id"] for i in r.json()["items"]]

    @task(2)
    def move(self) -> None:
        if len(self.items) < 2:
            return
        item, anchor = random.sample(self.items, 2)
        with self.client.post(
            f"{self.playlist}/items/{item}/move",
            json={"after_item_id": anchor},
            name="playlist/move",
            catch_response=True,
        ) as r:
            if r.status_code == 409:  # removed by someone else: the client refetches
                r.success()

    # --- Music Control Delegation -------------------------------------------------------

    @task(2)
    def command(self) -> None:
        self.client.post(
            f"/api/v1/devices/{SEED['device_id']}/commands",
            json={"command": random.choice(["play", "pause", "next"])},
            name="delegation/command",
        )

    @task(1)
    def player_state(self) -> None:
        self.client.get(f"/api/v1/devices/{SEED['device_id']}/state", name="delegation/state")
