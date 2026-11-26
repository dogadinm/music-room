import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/auth.dart';
import '../../core/models.dart';
import '../../core/realtime.dart';
import '../common.dart';
import 'user_profile_screen.dart';

class FriendsScreen extends StatefulWidget {
  const FriendsScreen({super.key});

  @override
  State<FriendsScreen> createState() => _FriendsScreenState();
}

class _FriendsScreenState extends State<FriendsScreen> {
  List<UserSummary> _friends = [];
  List<Json> _incoming = [];
  List<Json> _outgoing = [];
  List<UserSummary> _results = [];
  final _search = TextEditingController();
  Timer? _debounce;
  StreamSubscription<Json>? _live;

  ApiClient get _api => context.read<ApiClient>();

  @override
  void initState() {
    super.initState();
    _load();
    final meId = context.read<AuthController>().me?.id;
    if (meId != null) {
      _live = context.read<Realtime>().watch('user:$meId').listen((m) {
        if ('${m['type']}'.startsWith('friend.')) _load();
      });
    }
  }

  @override
  void dispose() {
    _live?.cancel();
    _debounce?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    await attempt(context, () async {
      final friends = await _api.get('/friends') as List;
      final requests = await _api.get('/friends/requests') as Json;
      if (!mounted) return;
      setState(() {
        _friends = [for (final f in friends) UserSummary.fromJson(f as Json)];
        _incoming = List<Json>.from(requests['incoming'] as List);
        _outgoing = List<Json>.from(requests['outgoing'] as List);
      });
    });
  }

  void _onSearch(String q) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 300), () async {
      if (q.trim().length < 2) {
        setState(() => _results = []);
        return;
      }
      final found = await attempt(
        context,
        () => _api.get('/users', query: {'q': q.trim()}),
      );
      if (found != null && mounted) {
        setState(
          () => _results = [
            for (final u in found as List) UserSummary.fromJson(u as Json),
          ],
        );
      }
    });
  }

  Future<void> _act(Future<dynamic> Function() action) async {
    await attempt(context, action);
    await _load();
  }

  void _open(UserSummary user) => Navigator.push(
    context,
    page('user_profile', UserProfileScreen(userId: user.id)),
  ).then((_) => _load());

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Friends')),
    body: ConstrainedPage(
      child: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            TextField(
              controller: _search,
              onChanged: _onSearch,
              decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search),
                hintText: 'Find people by name',
              ),
            ),
            for (final u in _results)
              ListTile(
                leading: Avatar(u),
                title: Text(u.displayName),
                onTap: () => _open(u),
              ),
            if (_incoming.isNotEmpty) ...[
              const _Header('Requests received'),
              for (final r in _incoming)
                ListTile(
                  leading: Avatar(UserSummary.fromJson(r['user'] as Json)),
                  title: Text(
                    UserSummary.fromJson(r['user'] as Json).displayName,
                  ),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      IconButton(
                        tooltip: 'Decline',
                        icon: const Icon(Icons.close),
                        onPressed: () => _act(
                          () => _api.delete('/friends/requests/${r['id']}'),
                        ),
                      ),
                      IconButton.filledTonal(
                        tooltip: 'Accept',
                        icon: const Icon(Icons.check),
                        onPressed: () => _act(
                          () =>
                              _api.post('/friends/requests/${r['id']}/accept'),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
            if (_outgoing.isNotEmpty) ...[
              const _Header('Requests sent'),
              for (final r in _outgoing)
                ListTile(
                  leading: Avatar(UserSummary.fromJson(r['user'] as Json)),
                  title: Text(
                    UserSummary.fromJson(r['user'] as Json).displayName,
                  ),
                  trailing: TextButton(
                    onPressed: () =>
                        _act(() => _api.delete('/friends/requests/${r['id']}')),
                    child: const Text('Cancel'),
                  ),
                ),
            ],
            const _Header('Friends'),
            if (_friends.isEmpty)
              const EmptyState(Icons.people_outline, 'No friends yet'),
            for (final f in _friends)
              ListTile(
                leading: Avatar(f),
                title: Text(f.displayName),
                onTap: () => _open(f),
              ),
          ],
        ),
      ),
    ),
  );
}

class _Header extends StatelessWidget {
  const _Header(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(0, 24, 0, 8),
    child: Text(text, style: Theme.of(context).textTheme.titleMedium),
  );
}
