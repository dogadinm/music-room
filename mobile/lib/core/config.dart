import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Build-time values (`--dart-define` or `--dart-define-from-file=.env`).
class BuildConfig {
  static const defaultApiUrl = String.fromEnvironment(
    'API_URL',
    defaultValue: 'http://localhost:8000',
  );

  /// OAuth "web" client id of the Google Cloud project (the back-end checks the
  /// id_token audience against it). Public value, not a secret.
  static const googleServerClientId = String.fromEnvironment(
    'GOOGLE_SERVER_CLIENT_ID',
  );
  static const googleClientId = String.fromEnvironment('GOOGLE_CLIENT_ID');
  static const facebookEnabled = bool.fromEnvironment(
    'FACEBOOK_ENABLED',
    defaultValue: true,
  );
}

/// The back-end address, configurable at runtime from the login screen (subject V.5).
class AppConfig extends ChangeNotifier {
  static const _key = 'api_url';

  AppConfig(this._prefs)
    : _apiUrl = _prefs.getString(_key) ?? BuildConfig.defaultApiUrl;

  final SharedPreferences _prefs;
  String _apiUrl;

  String get apiUrl => _apiUrl;

  String get wsUrl {
    final uri = Uri.parse(_apiUrl);
    return uri.replace(scheme: uri.scheme == 'https' ? 'wss' : 'ws').toString();
  }

  Future<void> setApiUrl(String value) async {
    var url = value.trim();
    while (url.endsWith('/')) {
      url = url.substring(0, url.length - 1);
    }
    _apiUrl = url;
    await _prefs.setString(_key, url);
    notifyListeners();
  }
}
