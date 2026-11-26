import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/api.dart';
import '../core/auth.dart';
import '../core/models.dart';
import 'common.dart';

/// Invited users of an event or a playlist (`basePath` = `/events/<id>` or `/playlists/<id>`).
class MembersScreen extends StatefulWidget {
  const MembersScreen({
    super.key,
    required this.basePath,
    required this.isOwner,
  });

  final String basePath;
  final bool isOwner;

  @override
  State<MembersScreen> createState() => _MembersScreenState();
}

class _MembersScreenState extends State<MembersScreen> {
  List<Json> _members = [];

  ApiClient get _api => context.read<ApiClient>();

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final data = await attempt(
      context,
      () => _api.get('${widget.basePath}/members'),
    );
    if (data != null && mounted) {
      setState(() => _members = List<Json>.from(data as List));
    }
  }

  Future<void> _invite() async {
    final friends = await attempt(context, () => _api.get('/friends'));
    if (friends == null || !mounted) return;
    final memberIds = _members.map((m) => (m['user'] as Json)['id']).toSet();
    final candidates = [
      for (final f in friends as List)
        if (!memberIds.contains((f as Json)['id'])) UserSummary.fromJson(f),
    ];
    final chosen = await showModalBottomSheet<UserSummary>(
      context: context,
      builder: (context) => candidates.isEmpty
          ? const EmptyState(
              Icons.people_outline,
              'All your friends are already invited',
            )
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
    if (chosen == null || !mounted) return;
    await attempt(
      context,
      () => _api.post('${widget.basePath}/members', {'user_id': chosen.id}),
    );
    await _load();
  }

  Future<void> _remove(String userId) async {
    final me = context.read<AuthController>().me?.id;
    await attempt(
      context,
      () => _api.delete('${widget.basePath}/members/$userId'),
    );
    if (!mounted) return;
    if (userId == me) {
      Navigator.pop(context, 'left');
    } else {
      await _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    final me = context.watch<AuthController>().me?.id;
    return Scaffold(
      appBar: AppBar(title: const Text('Invited users')),
      floatingActionButton: widget.isOwner
          ? FloatingActionButton.extended(
              onPressed: _invite,
              icon: const Icon(Icons.person_add),
              label: const Text('Invite a friend'),
            )
          : null,
      body: ConstrainedPage(
        child: ListView(
          children: [
            for (final m in _members)
              ListTile(
                leading: Avatar(UserSummary.fromJson(m['user'] as Json)),
                title: Text(
                  UserSummary.fromJson(m['user'] as Json).displayName,
                ),
                subtitle: Text('${m['role']}'),
                trailing: m['role'] == 'owner'
                    ? null
                    : (widget.isOwner || (m['user'] as Json)['id'] == me)
                    ? IconButton(
                        tooltip: (m['user'] as Json)['id'] == me
                            ? 'Leave'
                            : 'Remove',
                        icon: const Icon(Icons.remove_circle_outline),
                        onPressed: () =>
                            _remove((m['user'] as Json)['id'] as String),
                      )
                    : null,
              ),
          ],
        ),
      ),
    );
  }
}
