import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/action_log.dart';
import '../../core/api.dart';
import '../../core/models.dart';
import '../../core/realtime.dart';
import '../common.dart';
import '../track_search_screen.dart';

/// Remote control of a friend's device, limited to the permissions of my license.
class RemoteControlScreen extends StatefulWidget {
  const RemoteControlScreen({super.key, required this.delegation});

  final Delegation delegation;

  @override
  State<RemoteControlScreen> createState() => _RemoteControlScreenState();
}

class _RemoteControlScreenState extends State<RemoteControlScreen> {
  PlayerState? _state;
  double? _volume;
  StreamSubscription<Json>? _live;

  ApiClient get _api => context.read<ApiClient>();
  String get _device => '/devices/${widget.delegation.deviceId}';

  @override
  void initState() {
    super.initState();
    _load();
    _live = context
        .read<Realtime>()
        .watch('device:${widget.delegation.deviceId}')
        .listen((m) {
          if (m['type'] == 'device.state') {
            setState(() => _state = PlayerState(m['data'] as Json));
          } else if (m['type'] == 'reconnected') {
            _load();
          }
        });
  }

  @override
  void dispose() {
    _live?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    final data = await attempt(context, () => _api.get('$_device/state'));
    if (data != null && mounted)
      setState(() => _state = PlayerState(data as Json));
  }

  Future<void> _send(String command, [Json extra = const {}]) async {
    context.read<ActionLogger>().log('remote.$command', {
      'device': widget.delegation.deviceId,
    });
    await attempt(
      context,
      () => _api.post('$_device/commands', {'command': command, ...extra}),
    );
  }

  Future<void> _playTrack() async {
    final track = await Navigator.push<Track>(
      context,
      page(
        'track_search',
        const TrackSearchScreen(title: 'Play on this device'),
      ),
    );
    if (track != null)
      await _send('play_track', {'track': track.toPlayerJson()});
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.delegation;
    final state = _state;
    final track = state?.track;
    return Scaffold(
      appBar: AppBar(title: Text(d.deviceName)),
      body: ConstrainedPage(
        maxWidth: 480,
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            Center(child: Cover(track?['cover_url'] as String?, size: 200)),
            const SizedBox(height: 16),
            Text(
              track == null ? 'Nothing playing' : '${track['title']}',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.titleLarge,
            ),
            Text(
              track == null
                  ? '${d.owner.displayName}\'s device'
                  : '${track['artist']}',
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 24),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                IconButton(
                  iconSize: 40,
                  icon: const Icon(Icons.skip_previous),
                  onPressed: d.canSkip ? () => _send('previous') : null,
                ),
                const SizedBox(width: 16),
                IconButton.filled(
                  iconSize: 56,
                  icon: Icon(
                    state?.isPlaying == true ? Icons.pause : Icons.play_arrow,
                  ),
                  onPressed: d.canPlayPause
                      ? () => _send(state?.isPlaying == true ? 'pause' : 'play')
                      : null,
                ),
                const SizedBox(width: 16),
                IconButton(
                  iconSize: 40,
                  icon: const Icon(Icons.skip_next),
                  onPressed: d.canSkip ? () => _send('next') : null,
                ),
              ],
            ),
            const SizedBox(height: 24),
            Row(
              children: [
                const Icon(Icons.volume_down),
                Expanded(
                  child: Slider(
                    value: _volume ?? (state?.volume ?? 100).toDouble(),
                    max: 100,
                    divisions: 20,
                    onChanged: d.canVolume
                        ? (v) => setState(() => _volume = v)
                        : null,
                    onChangeEnd: d.canVolume
                        ? (v) async {
                            await _send('volume', {'volume': v.round()});
                            setState(() => _volume = null);
                          }
                        : null,
                  ),
                ),
                const Icon(Icons.volume_up),
              ],
            ),
            const SizedBox(height: 16),
            if (d.canSkip)
              OutlinedButton.icon(
                onPressed: _playTrack,
                icon: const Icon(Icons.library_music),
                label: const Text('Choose a track'),
              ),
            const SizedBox(height: 16),
            Text(
              'Your license: ${[if (d.canPlayPause) 'play/pause', if (d.canSkip) 'skip', if (d.canVolume) 'volume'].join(', ')}',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
  }
}
