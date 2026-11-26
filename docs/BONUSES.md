# Bonuses

The bonuses only count if the mandatory part is perfect; they were built after it.

## VI.1 Multi-platform: responsive Web

The Flutter code base also builds for the Web (`make web` → http://localhost:8090,
or `make mobile-web` in dev).

* Under 840 px wide: bottom navigation bar (phone layout). Above it: side `NavigationRail`
  (tablet/desktop layout), forms and lists capped at 720 px and centred.
* Mini player on every screen (`MaterialApp.builder`).
* Platform-specific features degrade gracefully: Google sign-in and BLE beacons show
  "available in the mobile app"; everything else (votes, playlists, delegation, offline cache)
  works in the browser.
* The back-end needed no change: same REST/WebSocket API, CORS configurable (`CORS_ORIGINS`).

## VI.2 IoT: iBeacon at events

* The organiser opens *Event → Beacon*: the server assigns a unique (major, minor) pair under the
  Music Room proximity UUID (`POST /events/{id}/beacon`). A physical iBeacon or any beacon
  simulator app at the venue is configured with these three values.
* *Events → Nearby* (radar icon) on Android scans BLE advertisements. The iBeacon frame
  (Apple company id `0x004C`, `02 15`, UUID, major, minor) is parsed by our code
  (`mobile/lib/core/beacons.dart`) and resolved with `GET /beacons/resolve`. The user then sees
  the event: description, **address / how to get there**, **music genres**, vote rules.
  Private events are only revealed to invited users.
* Fallback on every platform (iOS hides iBeacon frames from BLE scans, browsers have no BLE):
  geofencing with `GET /nearby/events?latitude&longitude&radius_m`, sorted by distance.

## VI.3 Free vs paid subscription

| | Free | Premium |
|---|---|---|
| Vote, suggest, edit in any event/playlist you can access | ✓ | ✓ |
| Own playlists | 3 | unlimited |
| Own events | 3 | unlimited |
| Friends controlling one of your devices | 1 | unlimited |

* `GET /me/subscription` (plan, limits, usage), `PUT /me/subscription` to switch.
  Limits are configurable in `.env` (`FREE_MAX_*`, `SUBSCRIPTIONS_ENFORCED`).
* Quotas are checked under a row lock on the user, so two parallel creations cannot both pass.
* Hitting a limit answers `403 premium_required`; the app shows an **Upgrade** action.
* Payment is simulated. A real store integration would verify the Google Play / App Store
  receipt server-side before switching the plan.

## VI.4 Offline mode

What works offline: browsing your playlists and their tracks, reordering and removing tracks.
What needs the network (and says so): catalog search, live votes, remote control.

* **Local copy**: `GET /sync?since=<cursor>` returns what changed since the last sync
  (content or membership), plus the full list of ids still accessible, so deleted or unshared
  playlists are dropped locally without tombstones. The cursor is the **server's** clock, never
  the phone's (`mobile/lib/core/offline.dart`).
* **Outbox**: offline edits are applied to the local copy (positions computed with the same
  fractional indexing as the server, `mobile/lib/core/ordering.dart`) and queued.
* **Replay**: back online, queued operations are sent **in order** with an
  `Idempotency-Key` header. The back-end stores the answer for 24 h
  (`backend/app/middleware/idempotency.py`), so an operation applied just before the
  connection dropped is not applied twice when retried.
* **Conflicts**: operations reference item ids, so most edits replay cleanly on top of other
  people's changes. If the track was removed meanwhile, the server answers `409`; the op is
  dropped and the user is told how many changes could not be applied. A final delta sync then
  aligns the local copy with the server (the server stays the source of truth, no stale data).

Tested end to end in a browser: edit while the network is cut, reconnect, and the server holds
exactly one copy of the change.
