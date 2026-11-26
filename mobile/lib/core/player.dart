import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:just_audio/just_audio.dart';

import 'api.dart';
import 'models.dart';
import 'realtime.dart';

/// The local music player (30 s previews from the catalog).
///
/// It is also the target of Music Control Delegation: it listens to `device:<id>` for
/// commands sent by the owner or by friends holding a license, applies them in `seq` order
/// (older commands are ignored) and reports its state back to the server.
class PlayerController extends ChangeNotifier {
  PlayerController(this.api, this.realtime) {
    _player.playerStateStream.listen((state) {
      if (state.processingState == ProcessingState.completed) {
        _onCompleted();
      }
      notifyListeners();
      _reportState();
    });
  }

  final ApiClient api;
  final Realtime realtime;
  final AudioPlayer _player = AudioPlayer();

  List<Track> queue = [];
  int index = -1;
  String? source; // e.g. "playlist:<id>" or "event:<id>"
  int volume = 100;

  /// Event owners plug their "play the next voted track" logic here.
  Future<void> Function()? onTrackFinished;

  String? deviceId;
  int _lastSeq = 0;
  StreamSubscription<Json>? _commands;
  Timer? _reportTimer;

  Track? get current =>
      index >= 0 && index < queue.length ? queue[index] : null;
  bool get isPlaying => _player.playing;

  Future<void> playQueue(List<Track> tracks, int start, {String? from}) async {
    queue = tracks;
    source = from;
    index = start;
    onTrackFinished = null;
    await _playCurrent();
  }

  Future<void> playSingle(
    Track track, {
    String? from,
    Future<void> Function()? onFinished,
  }) async {
    queue = [track];
    index = 0;
    source = from;
    onTrackFinished = onFinished;
    await _playCurrent();
  }

  Future<void> _playCurrent() async {
    final track = current;
    notifyListeners();
    if (track?.previewUrl == null) return;
    try {
      await _player.setUrl(track!.previewUrl!);
      unawaited(_player.play());
    } catch (e) {
      debugPrint('player: $e');
    }
  }

  Future<void> toggle() async => _player.playing ? pause() : resume();

  Future<void> pause() async {
    await _player.pause();
    notifyListeners();
  }

  Future<void> resume() async {
    if (current == null) return;
    unawaited(_player.play());
    notifyListeners();
  }

  Future<void> next() async {
    if (onTrackFinished != null) return onTrackFinished!();
    if (index + 1 < queue.length) {
      index++;
      await _playCurrent();
    } else {
      await _player.stop();
      notifyListeners();
    }
  }

  Future<void> previous() async {
    if (index > 0) {
      index--;
      await _playCurrent();
    } else {
      await _player.seek(Duration.zero);
    }
  }

  Future<void> setVolume(int value) async {
    volume = value.clamp(0, 100);
    await _player.setVolume(volume / 100);
    notifyListeners();
    _reportState();
  }

  Future<void> stop() async {
    await _player.stop();
    queue = [];
    index = -1;
    source = null;
    onTrackFinished = null;
    notifyListeners();
  }

  Future<void> _onCompleted() async {
    if (onTrackFinished != null) {
      await onTrackFinished!();
    } else {
      await next();
    }
  }

  // --- delegation -------------------------------------------------------------------

  /// Start obeying remote commands for this device (its server-side id).
  void attachDevice(String id) {
    if (deviceId == id) return;
    deviceId = id;
    _commands?.cancel();
    _commands = realtime.watch('device:$id').listen(_onDeviceMessage);
    _reportState();
  }

  void detachDevice() {
    _commands?.cancel();
    _commands = null;
    deviceId = null;
  }

  Future<void> _onDeviceMessage(Json message) async {
    if (message['type'] != 'device.command') return;
    final data = message['data'] as Json;
    final seq = data['seq'] as int? ?? 0;
    if (seq <= _lastSeq) return; // older or duplicated command
    _lastSeq = seq;
    switch (data['command']) {
      case 'play':
        await resume();
      case 'pause':
        await pause();
      case 'next':
        await next();
      case 'previous':
        await previous();
      case 'volume':
        await setVolume(data['volume'] as int? ?? volume);
      case 'play_track':
        final t = data['track'] as Json;
        await playSingle(
          Track.fromJson({...t, 'id': t['track_id']}),
          from: 'remote',
        );
    }
    _reportState();
  }

  void _reportState() {
    if (deviceId == null) return;
    _reportTimer?.cancel();
    _reportTimer = Timer(const Duration(milliseconds: 400), () async {
      final track = current;
      try {
        await api.put('/devices/$deviceId/state', {
          'is_playing': _player.playing,
          'track': track?.toPlayerJson(),
          'position_ms': _player.position.inMilliseconds,
          'volume': volume,
          'last_seq': _lastSeq,
        });
      } on ApiException {
        // best effort
      }
    });
  }

  @override
  void dispose() {
    _commands?.cancel();
    _player.dispose();
    super.dispose();
  }
}
