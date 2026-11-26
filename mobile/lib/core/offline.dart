import 'dart:async';
import 'dart:convert';

import 'package:connectivity_plus/connectivity_plus.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'models.dart';
import 'ordering.dart';

/// Offline mode (bonus VI.4).
///
/// * Keeps a local copy of the user's playlists (and profile / friends) refreshed with the
///   back-end delta sync (`GET /sync?since=<server cursor>`).
/// * While offline, playlists open from that copy and edits (move / remove) are applied
///   locally and queued in an outbox.
/// * Back online, the outbox is replayed **in order** with an `Idempotency-Key` per operation,
///   so an operation that reached the server before the connection dropped is not applied
///   twice. Operations that became impossible (track removed meanwhile → 409) are dropped
///   and reported. Then a delta sync brings the server's truth back.
class OfflineStore extends ChangeNotifier {
  OfflineStore(this.api, this._prefs) {
    _outbox = [
      for (final op in jsonDecode(_prefs.getString(_outboxKey) ?? '[]') as List)
        op as Json,
    ];
    _playlists = Map<String, Json>.from(
      jsonDecode(_prefs.getString(_playlistsKey) ?? '{}') as Map,
    );
  }

  static const _outboxKey = 'offline_outbox';
  static const _playlistsKey = 'offline_playlists';
  static const _cursorKey = 'offline_cursor';

  final ApiClient api;
  final SharedPreferences _prefs;
  late List<Json> _outbox;
  late Map<String, Json> _playlists;
  StreamSubscription<List<ConnectivityResult>>? _connectivity;
  bool online = true;
  bool _flushing = false;
  String? lastReport;

  int get pending => _outbox.length;
  List<Json> get playlists =>
      _playlists.values.toList()
        ..sort((a, b) => '${a['name']}'.compareTo('${b['name']}'));
  Json? playlist(String id) => _playlists[id];

  void start() {
    _connectivity = Connectivity().onConnectivityChanged.listen((results) {
      final nowOnline = results.any((r) => r != ConnectivityResult.none);
      if (nowOnline && !online) {
        online = true;
        notifyListeners();
        reconnect();
      } else if (!nowOnline && online) {
        online = false;
        notifyListeners();
      }
    });
    reconnect();
  }

  /// Called when an API call failed for lack of network.
  void markOffline() {
    if (online) {
      online = false;
      notifyListeners();
    }
  }

  Future<void> reconnect() async {
    await flush();
    await sync();
  }

  Future<void> sync() async {
    final cursor = _prefs.getString(_cursorKey);
    try {
      final data = await api.get('/sync', query: {'since': ?cursor}) as Json;
      final ids = Set<String>.from(data['playlist_ids'] as List);
      _playlists.removeWhere((id, _) => !ids.contains(id));
      for (final p in data['playlists'] as List) {
        final json = p as Json;
        _playlists[json['id'] as String] = json;
      }
      await _prefs.setString(_playlistsKey, jsonEncode(_playlists));
      await _prefs.setString(_cursorKey, data['server_time'] as String);
      online = true;
      notifyListeners();
    } on ApiException catch (e) {
      if (e.isOffline) markOffline();
    }
  }

  /// Keep the local copy of a playlist up to date when it is loaded online.
  Future<void> savePlaylist(Json playlist) async {
    if (playlist['my_role'] == null)
      return; // only playlists I belong to are kept offline
    _playlists[playlist['id'] as String] = playlist;
    await _prefs.setString(_playlistsKey, jsonEncode(_playlists));
  }

  /// Queue an edit made offline and apply it to the local copy.
  Future<void> enqueue({
    required String playlistId,
    required String method,
    required String path,
    Json? body,
  }) async {
    _outbox.add({
      'key': ApiClient.newIdempotencyKey(),
      'method': method,
      'path': path,
      'body': body,
      'playlist_id': playlistId,
    });
    _applyLocally(playlistId, path, method, body);
    await _prefs.setString(_outboxKey, jsonEncode(_outbox));
    await _prefs.setString(_playlistsKey, jsonEncode(_playlists));
    notifyListeners();
  }

  void _applyLocally(
    String playlistId,
    String path,
    String method,
    Json? body,
  ) {
    final playlist = _playlists[playlistId];
    if (playlist == null) return;
    final items = [
      for (final i in playlist['items'] as List) Json.from(i as Map),
    ]..sort((a, b) => '${a['position']}'.compareTo('${b['position']}'));
    final itemId = path.split('/items/').last.split('/').first;
    if (method == 'DELETE') {
      items.removeWhere((i) => i['id'] == itemId);
    } else if (path.endsWith('/move')) {
      final moved = items.firstWhere(
        (i) => i['id'] == itemId,
        orElse: () => {},
      );
      if (moved.isEmpty) return;
      items.remove(moved);
      final afterId = body?['after_item_id'];
      final index = afterId == null
          ? 0
          : items.indexWhere((i) => i['id'] == afterId) + 1;
      final before = index == 0 ? null : '${items[index - 1]['position']}';
      final after = index >= items.length
          ? null
          : '${items[index]['position']}';
      moved['position'] = keyBetween(before, after);
      items.insert(index, moved);
    }
    playlist['items'] = items;
  }

  /// Replay queued edits in order. Stops at the first network failure.
  Future<void> flush() async {
    if (_flushing || _outbox.isEmpty) return;
    _flushing = true;
    var applied = 0;
    var dropped = 0;
    try {
      while (_outbox.isNotEmpty) {
        final op = _outbox.first;
        try {
          if (op['method'] == 'DELETE') {
            await api.delete(op['path'] as String, op['key'] as String);
          } else {
            await api.post(
              op['path'] as String,
              op['body'],
              op['key'] as String,
            );
          }
          applied++;
        } on ApiException catch (e) {
          if (e.isOffline) {
            markOffline();
            break;
          }
          dropped++; // conflict with someone else's change: the server state wins
        }
        _outbox.removeAt(0);
        await _prefs.setString(_outboxKey, jsonEncode(_outbox));
      }
    } finally {
      _flushing = false;
    }
    if (applied + dropped > 0) {
      lastReport = dropped == 0
          ? 'Synchronised $applied offline change(s)'
          : 'Synchronised $applied change(s); $dropped could not be applied '
                'because others changed the same tracks';
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _connectivity?.cancel();
    super.dispose();
  }
}
