import 'package:device_info_plus/device_info_plus.dart';
import 'package:flutter/foundation.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

/// Who is calling: sent as headers with every request and stored in the back-end logs
/// (platform, device, application version, stable device id).
class ClientInfo {
  ClientInfo({
    required this.platform,
    required this.model,
    required this.appVersion,
    required this.deviceId,
  });

  final String platform;
  final String model;
  final String appVersion;
  final String deviceId;

  Map<String, String> get headers => {
        'X-Platform': platform,
        'X-Device-Model': model,
        'X-App-Version': appVersion,
        'X-Device-Id': deviceId,
      };

  static Future<ClientInfo> load(SharedPreferences prefs) async {
    var deviceId = prefs.getString('device_id');
    if (deviceId == null) {
      deviceId = const Uuid().v4();
      await prefs.setString('device_id', deviceId);
    }
    var version = 'unknown';
    try {
      final package = await PackageInfo.fromPlatform();
      version = '${package.version}+${package.buildNumber}';
    } catch (_) {}
    var platform = kIsWeb ? 'web' : defaultTargetPlatform.name.toLowerCase();
    var model = 'unknown';
    try {
      final plugin = DeviceInfoPlugin();
      if (kIsWeb) {
        final info = await plugin.webBrowserInfo;
        model = info.browserName.name;
      } else if (defaultTargetPlatform == TargetPlatform.android) {
        final info = await plugin.androidInfo;
        model = '${info.manufacturer} ${info.model}';
      } else if (defaultTargetPlatform == TargetPlatform.iOS) {
        final info = await plugin.iosInfo;
        model = info.utsname.machine;
        platform = 'ios';
      }
    } catch (_) {}
    return ClientInfo(
      platform: platform,
      model: model.length > 64 ? model.substring(0, 64) : model,
      appVersion: version,
      deviceId: deviceId,
    );
  }
}
