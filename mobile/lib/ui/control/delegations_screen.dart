import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/models.dart';
import '../common.dart';

/// Licenses of one device: which friends may control it, with which permissions.
class DelegationsScreen extends StatefulWidget {
  const DelegationsScreen({super.key, required this.device});

  final Device device;

  @override
  State<DelegationsScreen> createState() => _DelegationsScreenState();
}

class _DelegationsScreenState extends State<DelegationsScreen> {
  List<Delegation> _items = [];

  ApiClient get _api => context.read<ApiClient>();
  String get _base => '/devices/${widget.device.id}/delegations';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final data = await attempt(context, () => _api.get(_base));
    if (data != null && mounted) {
      setState(
        () => _items = [for (final d in data as List) Delegation(d as Json)],
      );
    }
  }

  Future<void> _grant() async {
    final friends = await attempt(context, () => _api.get('/friends'));
    if (friends == null || !mounted) return;
    final taken = _items.map((d) => d.delegate.id).toSet();
    final candidates = [
      for (final f in friends as List)
        if (!taken.contains((f as Json)['id'])) UserSummary.fromJson(f),
    ];
    final friend = await showModalBottomSheet<UserSummary>(
      context: context,
      builder: (context) => candidates.isEmpty
          ? const EmptyState(Icons.people_outline, 'No friend left to add')
          : ListView(
              children: [
                for (final u in candidates)
                  ListTile(
                    leading: Avatar(u),
                    title: Text(u.displayName),
                    onTap: () => Navigator.pop(context, u),
                  ),
              ],
            ),
    );
    if (friend == null || !mounted) return;
    await attempt(
      context,
      () => _api.post(_base, {
        'user_id': friend.id,
        'can_play_pause': true,
        'can_skip': true,
        'can_volume': false,
      }),
    );
    await _load();
  }

  Future<void> _update(Delegation d, String field, bool value) async {
    await attempt(context, () => _api.patch('$_base/${d.id}', {field: value}));
    await _load();
  }

  Future<void> _expire(Delegation d) async {
    final hours = await showDialog<int>(
      context: context,
      builder: (context) => SimpleDialog(
        title: const Text('License valid for'),
        children: [
          for (final (label, h) in [
            ('1 hour', 1),
            ('Tonight (6 h)', 6),
            ('1 day', 24),
            ('No limit', 0),
          ])
            SimpleDialogOption(
              onPressed: () => Navigator.pop(context, h),
              child: Text(label),
            ),
        ],
      ),
    );
    if (hours == null || !mounted) return;
    final expires = hours == 0
        ? null
        : DateTime.now().add(Duration(hours: hours)).toUtc().toIso8601String();
    await attempt(
      context,
      () => _api.patch('$_base/${d.id}', {'expires_at': expires}),
    );
    await _load();
  }

  Future<void> _revoke(Delegation d) async {
    await attempt(context, () => _api.delete('$_base/${d.id}'));
    await _load();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.device.name)),
    floatingActionButton: FloatingActionButton.extended(
      onPressed: _grant,
      icon: const Icon(Icons.person_add),
      label: const Text('Give control to a friend'),
    ),
    body: ConstrainedPage(
      child: _items.isEmpty
          ? const EmptyState(
              Icons.lock_person_outlined,
              'Only you control this device',
            )
          : ListView(
              padding: const EdgeInsets.only(bottom: 96),
              children: [
                for (final d in _items)
                  Card(
                    margin: const EdgeInsets.all(8),
                    child: Column(
                      children: [
                        ListTile(
                          leading: Avatar(d.delegate),
                          title: Text(d.delegate.displayName),
                          subtitle: Text(
                            d.expiresAt == null
                                ? 'No time limit'
                                : 'Until ${MaterialLocalizations.of(context).formatShortDate(d.expiresAt!)} '
                                      '${TimeOfDay.fromDateTime(d.expiresAt!).format(context)}',
                          ),
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              IconButton(
                                tooltip: 'Time limit',
                                icon: const Icon(Icons.timer_outlined),
                                onPressed: () => _expire(d),
                              ),
                              IconButton(
                                tooltip: 'Revoke',
                                icon: const Icon(Icons.delete_outline),
                                onPressed: () => _revoke(d),
                              ),
                            ],
                          ),
                        ),
                        SwitchListTile(
                          dense: true,
                          title: const Text('Play / pause'),
                          value: d.canPlayPause,
                          onChanged: (v) => _update(d, 'can_play_pause', v),
                        ),
                        SwitchListTile(
                          dense: true,
                          title: const Text('Skip and choose tracks'),
                          value: d.canSkip,
                          onChanged: (v) => _update(d, 'can_skip', v),
                        ),
                        SwitchListTile(
                          dense: true,
                          title: const Text('Volume'),
                          value: d.canVolume,
                          onChanged: (v) => _update(d, 'can_volume', v),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
    ),
  );
}
