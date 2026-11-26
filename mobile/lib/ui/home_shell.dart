import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/api.dart';
import '../core/models.dart';
import '../core/offline.dart';
import '../core/player.dart';
import '../core/realtime.dart';
import 'common.dart';
import 'control/control_screen.dart';
import 'events/events_screen.dart';
import 'playlists/playlists_screen.dart';
import 'profile/profile_screen.dart';

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _tab = 0;

  static const _destinations = [
    (Icons.how_to_vote_outlined, Icons.how_to_vote, 'Events'),
    (Icons.queue_music_outlined, Icons.queue_music, 'Playlists'),
    (Icons.speaker_group_outlined, Icons.speaker_group, 'Control'),
    (Icons.person_outline, Icons.person, 'Profile'),
  ];

  @override
  void initState() {
    super.initState();
    context.read<Realtime>().start();
    final offline = context.read<OfflineStore>()..start();
    offline.addListener(_onOfflineReport);
    _attachThisDevice();
  }

  String? _shownReport;

  void _onOfflineReport() {
    final report = context.read<OfflineStore>().lastReport;
    if (report != null && report != _shownReport && mounted) {
      _shownReport = report;
      showMessage(context, report);
    }
  }

  /// This phone becomes a player friends can control (Music Control Delegation).
  Future<void> _attachThisDevice() async {
    try {
      final devices = await context.read<ApiClient>().get('/devices') as List;
      final current = devices
          .map((d) => Device(d as Json))
          .where((d) => d.isCurrent);
      if (current.isNotEmpty && mounted) {
        context.read<PlayerController>().attachDevice(current.first.id);
      }
    } on ApiException {
      // offline: retried next launch
    }
  }

  @override
  void dispose() {
    context.read<Realtime>().stop();
    context.read<PlayerController>().detachDevice();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final body = IndexedStack(
      index: _tab,
      children: const [
        EventsScreen(),
        PlaylistsScreen(),
        ControlScreen(),
        ProfileScreen(),
      ],
    );
    final wide = MediaQuery.sizeOf(context).width >= 840;
    if (wide) {
      return Scaffold(
        body: Row(
          children: [
            NavigationRail(
              selectedIndex: _tab,
              labelType: NavigationRailLabelType.all,
              onDestinationSelected: (i) => setState(() => _tab = i),
              leading: const Padding(
                padding: EdgeInsets.symmetric(vertical: 16),
                child: Icon(Icons.graphic_eq, size: 32),
              ),
              destinations: [
                for (final (icon, selected, label) in _destinations)
                  NavigationRailDestination(
                    icon: Icon(icon),
                    selectedIcon: Icon(selected),
                    label: Text(label),
                  ),
              ],
            ),
            const VerticalDivider(width: 1),
            Expanded(
              child: Column(
                children: [
                  const OfflineBanner(),
                  Expanded(child: body),
                  const MiniPlayer(),
                ],
              ),
            ),
          ],
        ),
      );
    }
    return Scaffold(
      body: Column(
        children: [
          const OfflineBanner(),
          Expanded(child: body),
          const MiniPlayer(),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: [
          for (final (icon, selected, label) in _destinations)
            NavigationDestination(
              icon: Icon(icon),
              selectedIcon: Icon(selected),
              label: label,
            ),
        ],
      ),
    );
  }
}

/// What is playing on this device, always visible.
class MiniPlayer extends StatelessWidget {
  const MiniPlayer({super.key});

  @override
  Widget build(BuildContext context) {
    final player = context.watch<PlayerController>();
    final track = player.current;
    if (track == null) return const SizedBox.shrink();
    return Material(
      color: Theme.of(context).colorScheme.surfaceContainerHigh,
      child: SafeArea(
        top: false,
        child: ListTile(
          leading: Cover(track.coverUrl, size: 40),
          title: Text(
            track.title,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          ),
          subtitle: Text(
            track.artist,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          ),
          trailing: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              IconButton(
                icon: Icon(player.isPlaying ? Icons.pause : Icons.play_arrow),
                onPressed: player.toggle,
              ),
              IconButton(
                icon: const Icon(Icons.skip_next),
                onPressed: player.next,
              ),
              IconButton(icon: const Icon(Icons.close), onPressed: player.stop),
            ],
          ),
        ),
      ),
    );
  }
}

/// Shown while the back-end cannot be reached: the app works from its local copy.
class OfflineBanner extends StatelessWidget {
  const OfflineBanner({super.key});

  @override
  Widget build(BuildContext context) {
    final offline = context.watch<OfflineStore>();
    if (offline.online && offline.pending == 0) return const SizedBox.shrink();
    final scheme = Theme.of(context).colorScheme;
    return Material(
      color: offline.online ? scheme.secondaryContainer : scheme.errorContainer,
      child: SafeArea(
        bottom: false,
        child: ListTile(
          dense: true,
          leading: Icon(offline.online ? Icons.sync : Icons.cloud_off),
          title: Text(
            offline.online
                ? 'Synchronising ${offline.pending} change(s)...'
                : 'Offline: your playlists are available, '
                      '${offline.pending} change(s) waiting',
          ),
          trailing: offline.online
              ? null
              : TextButton(
                  onPressed: offline.reconnect,
                  child: const Text('Retry'),
                ),
        ),
      ),
    );
  }
}
