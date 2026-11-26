import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:music_room/core/api.dart';
import 'package:music_room/core/auth.dart';
import 'package:music_room/core/beacons.dart';
import 'package:music_room/core/client_info.dart';
import 'package:music_room/core/config.dart';
import 'package:music_room/core/models.dart';
import 'package:music_room/core/ordering.dart';

import 'dart:math';

import 'package:music_room/ui/auth/login_screen.dart';
import 'package:music_room/ui/auth/register_screen.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  test(
    'client fractional keys keep a total order (same algorithm as the server)',
    () {
      final rng = Random(7);
      final keys = <String>[];
      for (var n = 0; n < 1000; n++) {
        final i = rng.nextInt(keys.length + 1);
        final key = keyBetween(
          i > 0 ? keys[i - 1] : null,
          i < keys.length ? keys[i] : null,
        );
        keys.insert(i, key);
      }
      final sorted = [...keys]..sort();
      expect(keys, sorted);
      expect(keys.toSet().length, keys.length);
      // Same output as app/services/ordering.py for known inputs.
      expect(keyBetween(null, null), 'V');
      expect(keyBetween('V', null), 'k');
      expect(keyBetween(null, 'V'), 'F');
      expect(keyBetween('5', '6'), '5V');
    },
  );

  test('iBeacon frames are parsed from Apple manufacturer data', () {
    final uuid = [0x4d, 0x55, 0x53, 0x49, 0x43, 0x52, 0x4f, 0x4f, 0x4d, 0x00];
    final frame = [
      0x02, 0x15, ...uuid, 0x00, 0x00, 0x00, 0x00, 0x00, 0x42, // proximity uuid
      0x30, 0x39, 0x00, 0x07, 0xC5, // major 12345, minor 7, power
    ];
    final beacon = parseIBeacon({0x004C: frame}, -60)!;
    expect(beacon.uuid, '4d555349-4352-4f4f-4d00-000000000042');
    expect(beacon.major, 12345);
    expect(beacon.minor, 7);
    expect(parseIBeacon({0x0059: frame}, -60), isNull);
    expect(
      parseIBeacon({
        0x004C: [0x10, 0x05],
      }, -60),
      isNull,
    );
  });

  test('password rule matches the back-end policy', () {
    expect(passwordRule('short1'), isNotNull);
    expect(passwordRule('onlyletters'), isNotNull);
    expect(passwordRule('Password1'), isNull);
  });

  test('playlist items sort by fractional position (byte order)', () {
    final playlist = Playlist({
      'id': 'p',
      'name': 'n',
      'owner': {'id': 'u', 'display_name': 'U'},
      'visibility': 'public',
      'edit_license': 'everyone',
      'version': 3,
      'items': [
        for (final pos in ['V', '0V', 'a', 'F'])
          {
            'id': pos,
            'position': pos,
            'track_id': 1,
            'title': pos,
            'artist': 'x',
          },
      ],
    });
    playlist.sortItems();
    expect(playlist.items.map((i) => i.position), ['0V', 'F', 'V', 'a']);
  });

  test(
    'queue and playlist rows map to catalog tracks by track_id, not row id',
    () {
      final row = {
        'id': '9e3c2f21-0886-4675-9006-6f9eafa2411a',
        'track_id': 3135556,
        'title': 'Veridis Quo',
        'artist': 'Daft Punk',
        'score': 1,
        'status': 'queued',
      };
      expect(EventTrack(row).track.id, 3135556);
      expect(PlaylistItem({...row, 'position': 'V'}).track.id, 3135556);
      expect(Track.fromJson({'id': 42, 'title': 't', 'artist': 'a'}).id, 42);
    },
  );

  test('api errors expose the server code and message', () {
    final e = ApiException(409, 'item_gone', 'Removed meanwhile');
    expect(e.code, 'item_gone');
    expect(e.isOffline, isFalse);
  });

  testWidgets('login form validates and server address is configurable', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final config = AppConfig(prefs);
    await config.setApiUrl('http://10.0.2.2:8000/');
    expect(config.apiUrl, 'http://10.0.2.2:8000');
    expect(config.wsUrl, 'ws://10.0.2.2:8000');

    final client = ClientInfo(
      platform: 'test',
      model: 'm',
      appVersion: '1',
      deviceId: 'd',
    );
    final auth = AuthController(ApiClient(config, client, TokenStore()));
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider.value(value: config),
          ChangeNotifierProvider.value(value: auth),
        ],
        child: const MaterialApp(home: LoginScreen()),
      ),
    );
    await tester.tap(find.text('Log in'));
    await tester.pump();
    expect(find.text('Enter your e-mail'), findsOneWidget);
    expect(find.text('Server: http://10.0.2.2:8000'), findsOneWidget);
  });
}
