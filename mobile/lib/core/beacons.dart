import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_blue_plus/flutter_blue_plus.dart';

import 'location.dart';

/// iBeacon frames inside BLE advertisements (IoT bonus).
///
/// Apple company id 0x004C, then `02 15`, a 16-byte proximity UUID, major (2 bytes),
/// minor (2 bytes) and the measured power. We parse the frame ourselves: the BLE plugin only
/// gives raw advertisements. iOS does not expose iBeacon frames through CoreBluetooth, so
/// beacon scanning runs on Android; every platform also has the geofencing fallback.
class IBeacon {
  const IBeacon(this.uuid, this.major, this.minor, this.rssi);

  final String uuid;
  final int major;
  final int minor;
  final int rssi;

  String get key => '$uuid/$major/$minor';
}

const _apple = 0x004C;

IBeacon? parseIBeacon(Map<int, List<int>> manufacturerData, int rssi) {
  final data = manufacturerData[_apple];
  if (data == null || data.length < 23 || data[0] != 0x02 || data[1] != 0x15)
    return null;
  String hex(int from, int to) => data
      .sublist(from, to)
      .map((b) => b.toRadixString(16).padLeft(2, '0'))
      .join();
  final uuid =
      '${hex(2, 6)}-${hex(6, 8)}-${hex(8, 10)}-${hex(10, 12)}-${hex(12, 18)}';
  final major = (data[18] << 8) | data[19];
  final minor = (data[20] << 8) | data[21];
  return IBeacon(uuid, major, minor, rssi);
}

bool get beaconScanSupported =>
    !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

/// Scans for [duration] and emits each iBeacon once.
Stream<IBeacon> scanBeacons({
  Duration duration = const Duration(seconds: 10),
}) async* {
  if (!beaconScanSupported) return;
  await currentPosition(); // Android only reports beacons to apps holding location permission
  final seen = <String>{};
  final controller = StreamController<IBeacon>();
  final sub = FlutterBluePlus.onScanResults.listen((results) {
    for (final r in results) {
      final beacon = parseIBeacon(r.advertisementData.manufacturerData, r.rssi);
      if (beacon != null && seen.add(beacon.key)) controller.add(beacon);
    }
  });
  await FlutterBluePlus.startScan(
    timeout: duration,
    androidUsesFineLocation: true,
  );
  unawaited(
    FlutterBluePlus.isScanning.where((s) => !s).first.then((_) async {
      await sub.cancel();
      await controller.close();
    }),
  );
  yield* controller.stream;
}
