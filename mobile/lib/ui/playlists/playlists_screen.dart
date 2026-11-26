import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/models.dart';
import '../../core/offline.dart';
import '../common.dart';
import 'playlist_form_screen.dart';
import 'playlist_screen.dart';

class PlaylistsScreen extends StatefulWidget {
  const PlaylistsScreen({super.key});

  @override
  State<PlaylistsScreen> createState() => _PlaylistsScreenState();
}

class _PlaylistsScreenState extends State<PlaylistsScreen> {
  String _scope = 'all';
  int _reload = 0;

  Future<void> _open(String id) async {
    await Navigator.push(
      context,
      page('playlist', PlaylistScreen(playlistId: id)),
    );
    setState(() => _reload++);
  }

  Future<void> _create() async {
    final created = await Navigator.push<Playlist>(
      context,
      page('playlist_form', const PlaylistFormScreen()),
    );
    if (created != null) await _open(created.id);
  }

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    final offline = context.read<OfflineStore>();
    return Scaffold(
      appBar: AppBar(title: const Text('Playlists')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _create,
        icon: const Icon(Icons.add),
        label: const Text('New playlist'),
      ),
      body: ConstrainedPage(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.all(12),
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: SegmentedButton<String>(
                  segments: const [
                    ButtonSegment(value: 'all', label: Text('All')),
                    ButtonSegment(value: 'discover', label: Text('Public')),
                    ButtonSegment(value: 'mine', label: Text('Mine')),
                    ButtonSegment(value: 'shared', label: Text('Shared')),
                  ],
                  selected: {_scope},
                  onSelectionChanged: (s) => setState(() => _scope = s.first),
                ),
              ),
            ),
            Expanded(
              child: Loader<List<PlaylistSummary>>(
                key: ValueKey('$_scope$_reload'),
                load: () async {
                  try {
                    return [
                      for (final p in await api.get(
                        '/playlists',
                        query: {'scope': _scope},
                      ) as List)
                        PlaylistSummary(p as Json),
                    ];
                  } on ApiException catch (e) {
                    if (!e.isOffline) rethrow;
                    offline.markOffline();
                    return [
                      for (final p in offline.playlists) PlaylistSummary(p),
                    ];
                  }
                },
                builder: (context, playlists, reload) => playlists.isEmpty
                    ? const EmptyState(
                        Icons.queue_music,
                        'No playlists here yet',
                      )
                    : RefreshIndicator(
                        onRefresh: () async => reload(),
                        child: ListView.builder(
                          itemCount: playlists.length,
                          itemBuilder: (context, i) {
                            final p = playlists[i];
                            return ListTile(
                              leading: Icon(
                                p.visibility == 'private'
                                    ? Icons.lock_outline
                                    : Icons.queue_music,
                              ),
                              title: Text(p.name),
                              subtitle: Text(
                                'by ${p.owner.displayName} · '
                                '${p.editLicense == 'everyone' ? 'everyone edits' : 'invited edit'}',
                              ),
                              trailing: p.myRole == null
                                  ? null
                                  : Chip(label: Text(p.myRole!)),
                              onTap: () => _open(p.id),
                            );
                          },
                        ),
                      ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
