import 'package:flutter/foundation.dart';
import 'package:flutter_facebook_auth/flutter_facebook_auth.dart';
import 'package:google_sign_in/google_sign_in.dart';

import 'api.dart';
import 'config.dart';
import 'models.dart';

enum AuthStatus { unknown, loggedOut, loggedIn }

/// Obtains provider tokens with the official SDKs. The back-end verifies them.
class SocialAuth {
  static bool _googleReady = false;

  static Future<String> googleIdToken() async {
    final google = GoogleSignIn.instance;
    if (!_googleReady) {
      await google.initialize(
        clientId: BuildConfig.googleClientId.isEmpty
            ? null
            : BuildConfig.googleClientId,
        serverClientId: BuildConfig.googleServerClientId.isEmpty
            ? null
            : BuildConfig.googleServerClientId,
      );
      _googleReady = true;
    }
    if (!google.supportsAuthenticate()) {
      throw ApiException(
        0,
        'unsupported',
        'Google sign-in is available in the mobile app',
      );
    }
    try {
      final account = await google.authenticate();
      final token = account.authentication.idToken;
      if (token == null) {
        throw ApiException(0, 'google', 'Google did not return an id token');
      }
      return token;
    } on GoogleSignInException catch (e) {
      if (e.code == GoogleSignInExceptionCode.canceled) {
        throw ApiException(0, 'cancelled', 'Sign-in cancelled');
      }
      throw ApiException(0, 'google', e.description ?? 'Google sign-in failed');
    }
  }

  static Future<String> facebookAccessToken() async {
    // "Classic" token: the only kind the Graph API debug_token endpoint can verify.
    final result = await FacebookAuth.instance.login(
      loginTracking: LoginTracking.enabled,
    );
    switch (result.status) {
      case LoginStatus.success:
        return result.accessToken!.tokenString;
      case LoginStatus.cancelled:
        throw ApiException(0, 'cancelled', 'Sign-in cancelled');
      default:
        throw ApiException(
          0,
          'facebook',
          result.message ?? 'Facebook sign-in failed',
        );
    }
  }
}

class AuthController extends ChangeNotifier {
  AuthController(this.api) {
    api.onSessionExpired = () {
      if (status == AuthStatus.loggedIn) _setLoggedOut();
    };
  }

  final ApiClient api;
  AuthStatus status = AuthStatus.unknown;
  Me? me;

  Future<void> init() async {
    await api.tokens.load();
    if (api.tokens.access == null) {
      _setLoggedOut();
      return;
    }
    try {
      await refreshMe();
      status = AuthStatus.loggedIn;
    } on ApiException catch (e) {
      // Offline at startup: keep the session, the app works from its cache.
      status = e.isOffline ? AuthStatus.loggedIn : AuthStatus.loggedOut;
    }
    notifyListeners();
  }

  Future<void> refreshMe() async {
    me = Me.fromJson(await api.get('/me') as Json);
    notifyListeners();
  }

  Future<void> _acceptTokens(Json data) async {
    await api.tokens.save(
      data['access_token'] as String,
      data['refresh_token'] as String,
    );
    me = Me.fromJson(data['user'] as Json);
    status = AuthStatus.loggedIn;
    notifyListeners();
  }

  void _setLoggedOut() {
    me = null;
    status = AuthStatus.loggedOut;
    notifyListeners();
  }

  Future<void> login(String email, String password) async {
    final data = await api.postPublic('/auth/login', {
      'email': email,
      'password': password,
    });
    await _acceptTokens(data as Json);
  }

  Future<String> register(String name, String email, String password) async {
    final data = await api.postPublic('/auth/register', {
      'display_name': name,
      'email': email,
      'password': password,
    });
    return (data as Json)['message'] as String;
  }

  Future<void> resendVerification(String email) =>
      api.postPublic('/auth/resend-verification', {'email': email});

  Future<void> forgotPassword(String email) =>
      api.postPublic('/auth/forgot-password', {'email': email});

  Future<void> resetPassword(String token, String password) => api.postPublic(
    '/auth/reset-password',
    {'token': token, 'new_password': password},
  );

  Future<void> loginWith(String provider) async {
    final token = provider == 'google'
        ? await SocialAuth.googleIdToken()
        : await SocialAuth.facebookAccessToken();
    final data = await api.postPublic('/auth/social/$provider', {
      'token': token,
    });
    await _acceptTokens(data as Json);
  }

  Future<void> link(String provider) async {
    final token = provider == 'google'
        ? await SocialAuth.googleIdToken()
        : await SocialAuth.facebookAccessToken();
    me = Me.fromJson(
      await api.post('/me/social/$provider', {'token': token}) as Json,
    );
    notifyListeners();
  }

  Future<void> unlink(String provider) async {
    me = Me.fromJson(await api.delete('/me/social/$provider') as Json);
    notifyListeners();
  }

  Future<void> changePassword(String? current, String next) async {
    final data = await api.post('/auth/change-password', {
      'current_password': current,
      'new_password': next,
    });
    await _acceptTokens(data as Json);
  }

  Future<void> logout({bool everywhere = false}) async {
    try {
      if (everywhere) {
        await api.post('/auth/logout-all');
      } else if (api.tokens.refresh != null) {
        await api.post('/auth/logout', {'refresh_token': api.tokens.refresh});
      }
    } on ApiException {
      // Logging out locally is enough when the server is unreachable.
    }
    await api.tokens.clear();
    _setLoggedOut();
  }
}
