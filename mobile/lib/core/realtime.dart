import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

import 'api.dart';
import 'models.dart';

/// One WebSocket per app, shared by every screen.
///
/// Screens call [watch] for a channel (`event:<id>`, `playlist:<id>`...) and get its messages.
/// After a reconnection a synthetic `{"type": "reconnected"}` message is emitted on every
/// watched channel so that screens refetch the state they may have missed.
class Realtime {
  Realtime(this.api);

  final ApiClient api;
  WebSocketChannel? _socket;
  StreamSubscription<dynamic>? _subscription;
  final _messages = StreamController<Json>.broadcast();
  final Map<String, int> _watchers = {};
  Timer? _ping;
  Timer? _retry;
  int _attempt = 0;
  bool _running = false;
  bool connected = false;

  void start() {
    if (_running) return;
    _running = true;
    _connect();
  }

  void stop() {
    _running = false;
    _retry?.cancel();
    _ping?.cancel();
    _subscription?.cancel();
    _socket?.sink.close();
    _socket = null;
    connected = false;
  }

  Stream<Json> watch(String channel) {
    late StreamController<Json> controller;
    StreamSubscription<Json>? inner;
    controller = StreamController<Json>(
      onListen: () {
        _watchers[channel] = (_watchers[channel] ?? 0) + 1;
        if (_watchers[channel] == 1) {
          _send({'action': 'subscribe', 'channel': channel});
        }
        inner = _messages.stream
            .where((m) => m['channel'] == channel)
            .listen(controller.add);
      },
      onCancel: () {
        inner?.cancel();
        final count = (_watchers[channel] ?? 1) - 1;
        if (count <= 0) {
          _watchers.remove(channel);
          _send({'action': 'unsubscribe', 'channel': channel});
        } else {
          _watchers[channel] = count;
        }
      },
    );
    return controller.stream;
  }

  void _send(Json message) {
    if (connected) _socket?.sink.add(jsonEncode(message));
  }

  Future<void> _connect() async {
    if (!_running) return;
    // A cheap authenticated call refreshes the access token first if it expired.
    try {
      await api.get('/me');
    } on ApiException catch (e) {
      if (!e.isOffline && e.status == 401) {
        _running = false;
        return;
      }
    }
    final token = api.tokens.access;
    if (token == null) return;
    final uri = Uri.parse('${api.config.wsUrl}/api/v1/ws')
        .replace(queryParameters: {'token': token});
    try {
      final socket = WebSocketChannel.connect(uri);
      await socket.ready;
      _socket = socket;
      connected = true;
      final wasReconnect = _attempt > 0;
      _attempt = 0;
      _subscription = socket.stream.listen(
        (raw) {
          final message = jsonDecode(raw as String);
          if (message is Map<String, dynamic>) _messages.add(message);
        },
        onDone: _scheduleReconnect,
        onError: (_) => _scheduleReconnect(),
      );
      for (final channel in _watchers.keys) {
        _send({'action': 'subscribe', 'channel': channel});
        if (wasReconnect) {
          _messages.add({'type': 'reconnected', 'channel': channel});
        }
      }
      _ping?.cancel();
      _ping = Timer.periodic(
        const Duration(seconds: 25),
        (_) => _send({'action': 'ping'}),
      );
    } catch (_) {
      _scheduleReconnect();
    }
  }

  void _scheduleReconnect() {
    connected = false;
    _ping?.cancel();
    _subscription?.cancel();
    _socket = null;
    if (!_running) return;
    _attempt++;
    final seconds = (1 << (_attempt.clamp(1, 5))).clamp(1, 30);
    _retry?.cancel();
    _retry = Timer(Duration(seconds: seconds), _connect);
  }
}
