# Music Room mobile app (Flutter)

Android, iOS and responsive Web from one code base. The app is a remote control of the
back-end: every rule (permissions, votes, ordering) is enforced server-side.

```bash
flutter pub get
cp .env.example .env            # then fill it
flutter run --dart-define-from-file=.env              # phone / emulator
flutter run -d chrome --dart-define-from-file=.env    # web
```

The back-end address can also be changed at runtime from the login screen (server icon).
Android emulator: `http://10.0.2.2:8000`; physical phone: your computer's LAN IP.

## Social login setup (ids stay out of git)

| Platform | Where |
|---|---|
| Google, all | `GOOGLE_SERVER_CLIENT_ID` in `mobile/.env` = the OAuth *Web* client id, also listed in the back-end `GOOGLE_CLIENT_IDS` |
| Google, Android | register the app's SHA-1 for an *Android* OAuth client in the same Google Cloud project |
| Google, iOS | `ios/Flutter/Secrets.xcconfig`: `GOOGLE_IOS_CLIENT_ID`, `GOOGLE_REVERSED_CLIENT_ID`, `GOOGLE_SERVER_CLIENT_ID` |
| Facebook, Android | `android/local.properties`: `facebook.appId=...`, `facebook.clientToken=...` |
| Facebook, iOS | `ios/Flutter/Secrets.xcconfig`: `FACEBOOK_APP_ID`, `FACEBOOK_CLIENT_TOKEN` |

Back-end side: `FACEBOOK_APP_ID` / `FACEBOOK_APP_SECRET` / `GOOGLE_CLIENT_IDS` in the root `.env`.

## Structure

```
lib/core/   config (server URL), API client (auth headers, token refresh, device headers),
            models, auth, realtime (WebSocket), player (+ delegation), action log
lib/ui/     screens: auth, events (Track Vote), playlists (Editor), control (Delegation),
            profile & friends
```
