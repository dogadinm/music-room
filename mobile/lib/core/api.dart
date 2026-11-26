import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:uuid/uuid.dart';

import 'client_info.dart';
import 'config.dart';

/// Error answered by the back-end: `{"detail": {"code", "message"}}`.
class ApiException implements Exception {
  ApiException(this.status, this.code, this.message);

  final int status;
  final String code;
  final String message;

  bool get isOffline => status == 0;

  @override
  String toString() => message;

  static ApiException from(DioException error) {
    final response = error.response;
    if (response == null) {
      return ApiException(0, 'offline', 'Cannot reach the server');
    }
    final data = response.data;
    if (data is Map && data['detail'] is Map) {
      final detail = data['detail'] as Map;
      return ApiException(
        response.statusCode ?? 0,
        '${detail['code'] ?? 'error'}',
        '${detail['message'] ?? 'Error'}',
      );
    }
    if (data is Map &&
        data['detail'] is List &&
        (data['detail'] as List).isNotEmpty) {
      final first = (data['detail'] as List).first;
      final msg = first is Map ? '${first['msg']}' : '$first';
      return ApiException(response.statusCode ?? 0, 'validation_error', msg);
    }
    return ApiException(
      response.statusCode ?? 0,
      'error',
      'Server error (${response.statusCode})',
    );
  }
}

/// Stores the token pair in the platform keychain / keystore.
class TokenStore {
  TokenStore([FlutterSecureStorage? storage])
    : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;
  String? access;
  String? refresh;

  Future<void> load() async {
    access = await _storage.read(key: 'access_token');
    refresh = await _storage.read(key: 'refresh_token');
  }

  Future<void> save(String accessToken, String refreshToken) async {
    access = accessToken;
    refresh = refreshToken;
    await _storage.write(key: 'access_token', value: accessToken);
    await _storage.write(key: 'refresh_token', value: refreshToken);
  }

  Future<void> clear() async {
    access = null;
    refresh = null;
    await _storage.delete(key: 'access_token');
    await _storage.delete(key: 'refresh_token');
  }
}

/// Thin REST client. The app is only a remote control: every rule lives on the server.
class ApiClient {
  ApiClient(this.config, this.client, this.tokens) {
    _dio = Dio(
      BaseOptions(
        connectTimeout: const Duration(seconds: 8),
        receiveTimeout: const Duration(seconds: 15),
        contentType: 'application/json',
      ),
    );
    _dio.interceptors.add(
      QueuedInterceptorsWrapper(
        onRequest: (options, handler) {
          options.baseUrl = '${config.apiUrl}/api/v1';
          options.headers.addAll(client.headers);
          final token = tokens.access;
          if (token != null && options.extra['auth'] != false) {
            options.headers['Authorization'] = 'Bearer $token';
          }
          handler.next(options);
        },
        onError: (error, handler) async {
          final request = error.requestOptions;
          final expired =
              error.response?.statusCode == 401 &&
              request.extra['auth'] != false &&
              request.extra['retried'] != true &&
              tokens.refresh != null;
          if (!expired) {
            return handler.next(error);
          }
          if (await _refresh()) {
            request.extra['retried'] = true;
            request.headers['Authorization'] = 'Bearer ${tokens.access}';
            try {
              return handler.resolve(await _dio.fetch(request));
            } on DioException catch (e) {
              return handler.next(e);
            }
          }
          onSessionExpired?.call();
          handler.next(error);
        },
      ),
    );
  }

  final AppConfig config;
  final ClientInfo client;
  final TokenStore tokens;
  late final Dio _dio;

  /// Called when the refresh token is rejected: the user must log in again.
  void Function()? onSessionExpired;

  Future<bool> _refresh() async {
    final refresh = tokens.refresh;
    if (refresh == null) return false;
    try {
      final response = await Dio().post(
        '${config.apiUrl}/api/v1/auth/refresh',
        data: {'refresh_token': refresh},
        options: Options(headers: client.headers),
      );
      final data = response.data as Map<String, dynamic>;
      await tokens.save(
        data['access_token'] as String,
        data['refresh_token'] as String,
      );
      return true;
    } on DioException catch (e) {
      if (e.response != null) await tokens.clear();
      return false;
    }
  }

  Future<dynamic> _send(
    String method,
    String path, {
    Object? body,
    Map<String, dynamic>? query,
    bool auth = true,
    String? idempotencyKey,
  }) async {
    try {
      final response = await _dio.request<dynamic>(
        path,
        data: body,
        queryParameters: query,
        options: Options(
          method: method,
          extra: {'auth': auth},
          headers: idempotencyKey == null
              ? null
              : {'Idempotency-Key': idempotencyKey},
        ),
      );
      return response.data;
    } on DioException catch (e) {
      throw ApiException.from(e);
    }
  }

  Future<dynamic> get(
    String path, {
    Map<String, dynamic>? query,
    bool auth = true,
  }) => _send('GET', path, query: query, auth: auth);

  Future<dynamic> post(String path, [Object? body, String? idempotencyKey]) =>
      _send(
        'POST',
        path,
        body: body ?? <String, dynamic>{},
        idempotencyKey: idempotencyKey,
      );

  Future<dynamic> postPublic(String path, Object body) =>
      _send('POST', path, body: body, auth: false);

  Future<dynamic> put(String path, Object body) =>
      _send('PUT', path, body: body);

  Future<dynamic> patch(String path, Object body) =>
      _send('PATCH', path, body: body);

  Future<dynamic> delete(String path, [String? idempotencyKey]) =>
      _send('DELETE', path, idempotencyKey: idempotencyKey);

  static String newIdempotencyKey() => const Uuid().v4();
}
