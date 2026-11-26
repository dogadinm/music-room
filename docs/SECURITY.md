# Security

## Implemented protections

### Accounts and sessions

| Threat | Protection |
|---|---|
| Password database leak | argon2id (OWASP parameters: 19 MiB, t=2, p=1), hashes upgraded at login when parameters change |
| Brute force on one account | 5 failures → account locked 15 min (`423`), counter updated atomically |
| Brute force / credential stuffing from one host | Redis rate limit per IP: 10/min on login, register, social login; 5/min on mail sending; 600 req/min per authenticated user on everything |
| User enumeration | same answer for unknown e-mail and wrong password; constant-time dummy hash for unknown e-mails; forgot-password and resend always answer `202` (registration still says "e-mail taken", accepted UX trade-off) |
| Session theft (stolen access token) | access JWT lives 15 min; `token_version` in the token is bumped by password change/reset and "log out everywhere", which kills every token at once |
| Session theft (stolen refresh token) | opaque random token, stored **hashed**, **rotated on every use**; if a rotated token is presented again, the whole session family is revoked (`refresh_token_reused`) |
| Forged social login | Google `id_token` signature, audience (our client ids), issuer and expiry are verified server-side; Facebook tokens are checked with `debug_token` against our app id and the user id is cross-checked |
| Account takeover through social login | a social e-mail matching an existing account is **not** merged silently (`409 account_exists`); the user must log in and link the provider explicitly |
| Mail links | random 64-char tokens, stored hashed, single use, expiry (24 h verify / 30 min reset), only the latest link of a kind is valid; reset logs out every session |
| Lockout of own account | the last login method cannot be unlinked |

### Data access

* Every route resolves the caller from the token and checks ownership or the license
  **on the object** (no IDOR): another user's device, delegation, private event or playlist
  answers **404** (existence not leaked), forbidden actions on visible objects answer **403**.
  Tested in `tests/test_security.py` and per feature.
* Profile sections are filtered server-side according to the relation (self / friend / other);
  the private section never leaves the server for anyone else.
* WebSocket channels are authorized at subscription with the same rules.
* Delegation licenses stop working as soon as they expire or the friendship ends.

### Input and transport

* Every body, query and path parameter is validated by Pydantic (types, lengths, ranges,
  unknown profile keys rejected). Request bodies limited to 1 MB (`413`).
* SQL only through SQLAlchemy with bound parameters; `LIKE` patterns are escaped.
* Track metadata comes from the catalog, **never from the client** (no injected titles/URLs).
* Headers: `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`,
  `Permissions-Policy`, HSTS in production. HTTPS must be terminated by the reverse proxy.
* `X-Forwarded-For` is trusted only from `FORWARDED_ALLOW_IPS` (default `127.0.0.1`), so a
  client cannot spoof its IP to escape rate limits.
* Secrets (`JWT_SECRET`, DB password, OAuth secrets) live only in `.env` (git-ignored,
  generated with random values by `make env`); the app refuses to start in production with the
  default JWT secret.

### Availability

* Rate limits as above; resource-level queuing, DB `lock_timeout` and pool timeout answer
  `503 busy` instead of piling up (see LOADTEST.md).
* Slow WebSocket consumers are disconnected (bounded send queue) instead of exhausting memory.

### Logging

Every API call (and every UI action posted to `/logs`) is stored in `action_logs` with the
user, platform, device model, app version, device id, route, status, duration and IP. This also
supports incident investigation.

## Identified hazards and practicable protections

| Hazard | Status / mitigation |
|---|---|
| **GPS spoofing** for `geo_time` votes | The position comes from the phone and can be faked. Mitigations: check on the server (done), cross-check with IP geolocation, require a BLE beacon of the venue (iBeacon bonus), short time windows |
| Vote stuffing with many accounts | One vote per account per track (DB constraint). Further: e-mail verification (done), `invited` license, CAPTCHA at sign-up, device attestation (Play Integrity / App Attest) |
| Access token in WebSocket query string | Short TTL; query strings are not logged by our middleware; always use `wss://` |
| Stolen phone with a valid session | `DELETE /devices/{id}` revokes that device's refresh tokens; "log out everywhere"; tokens should be stored in Keychain/Keystore (the app uses `flutter_secure_storage`) |
| Distributed brute force (many IPs) | per-account lockout covers it; add CAPTCHA after failures, breached-password check (HIBP k-anonymity) |
| DoS / volumetric attacks | out of scope for the app: reverse proxy / CDN limits (nginx `limit_req`, Cloudflare) |
| Compromised third party (Deezer, Google) | we only store metadata; outbound calls have timeouts; failures map to `502` without breaking the rest |
| Leaked `.env` | rotate `JWT_SECRET` (invalidates every token), DB password and OAuth secrets; production secrets belong in a secret manager |
| Dependency vulnerabilities | locked versions (`uv.lock`); run `pip-audit` / Dependabot in CI |
| Log data | logs contain user ids and IPs (personal data): restrict access, set a retention period (GDPR) |
| Mailbox flooding through "forgot password" | 5/min per IP; per-address cooldown would be the next step |
