import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/auth.dart';
import '../../core/models.dart';
import '../../core/player.dart';
import '../../core/realtime.dart';
import '../common.dart';
import 'delegations_screen.dart';
import 'remote_control_screen.dart';

/// Music Control Delegation: my devices (and who may control them) and my friends' devices
/// that I am allowed to control.
class ControlScreen extends StatefulWidget {
  const ControlScreen({super.key});

  @override
  State<ControlScreen> createState() => _ControlScreenState();
}

class _ControlScreenState extends State<ControlScreen> {
  List<Device> _devices = [];
  List<Delegation> _controllable = [];
  StreamSubscription<Json>? _live;

  ApiClient get _api => context.read<ApiClient>();

  @override
  void initState() {
    super.initState();
    _load();
    final me = context.read<AuthController>().me?.id;
    if (me != null) {
      _live = context.read<Realtime>().watch('user:$me').listen((m) {
        if ('${m['type']}'.startsWith('delegation.')) _load();
      });
    }
  }

  @override
  void dispose() {
    _live?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    await attempt(context, () async {
      final devices = await _api.get('/devices') as List;
      final controllable = await _api.get('/delegations') as List;
      if (!mounted) return;
      setState(() {
        _devices = [for (final d in devices) Device(d as Json)];
        _controllable = [for (final d in controllable) Delegation(d as Json)];
      });
    });
  }

  Future<void> _rename(Device device) async {
    final controller = TextEditingController(text: device.name);
    final name = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Rename device'),
        content: TextField(controller: controller, autofocus: true),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    if (name == null || name.isEmpty || !mounted) return;
    await attempt(
      context,
      () => _api.patch('/devices/${device.id}', {'name': name}),
    );
    await _load();
  }

  Future<void> _forget(Device device) async {
    await attempt(context, () => _api.delete('/devices/${device.id}'));
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final player = context.watch<PlayerController>();
    return Scaffold(
      appBar: AppBar(title: const Text('Music control')),
      body: ConstrainedPage(
        child: RefreshIndicator(
          onRefresh: _load,
          child: ListView(
            padding: const EdgeInsets.all(12),
            children: [
              Text(
                'My devices',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const Text(
                'Choose which friends may control each device, and what they may do.',
              ),
              const SizedBox(height: 8),
              for (final d in _devices)
                Card(
                  child: ListTile(
                    leading: Icon(
                      d.platform == 'web' ? Icons.laptop : Icons.smartphone,
                      color: d.isCurrent
                          ? Theme.of(context).colorScheme.primary
                          : null,
                    ),
                    title: Text(
                      d.isCurrent ? '${d.name} (this device)' : d.name,
                    ),
                    subtitle: Text(
                      d.isCurrent
                          ? (player.current == null
                                ? 'Idle'
                                : '${player.isPlaying ? 'Playing' : 'Paused'}: '
                                      '${player.current!.title}')
                          : '${d.platform} · ${d.model}',
                    ),
                    onTap: () => Navigator.push(
                      context,
                      page('delegations', DelegationsScreen(device: d)),
                    ),
                    trailing: PopupMenuButton<String>(
                      onSelected: (a) =>
                          a == 'rename' ? _rename(d) : _forget(d),
                      itemBuilder: (_) => [
                        const PopupMenuItem(
                          value: 'rename',
                          child: Text('Rename'),
                        ),
                        if (!d.isCurrent)
                          const PopupMenuItem(
                            value: 'forget',
                            child: Text('Remove and log it out'),
                          ),
                      ],
                    ),
                  ),
                ),
              const SizedBox(height: 24),
              Text(
                "Friends' devices I control",
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              if (_controllable.isEmpty)
                const EmptyState(
                  Icons.speaker_group_outlined,
                  'When a friend gives you control of a device, it shows up here.',
                ),
              for (final d in _controllable)
                Card(
                  child: ListTile(
                    leading: Avatar(d.owner),
                    title: Text(d.deviceName),
                    subtitle: Text('${d.owner.displayName}\'s device'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => Navigator.push(
                      context,
                      page(
                        'remote_control',
                        RemoteControlScreen(delegation: d),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
