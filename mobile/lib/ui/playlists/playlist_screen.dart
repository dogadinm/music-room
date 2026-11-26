import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/models.dart';
import '../../core/offline.dart';
import '../../core/player.dart';
import '../../core/realtime.dart';
import '../common.dart';
import '../members_screen.dart';
import '../track_search_screen.dart';
import 'playlist_form_screen.dart';

/// Music Playlist Editor: several users edit the same playlist in real time.
///
/// Every change is an operation on item ids ("move X after Y"), applied by the server one
/// after the other and broadcast with an increasing `version`. The screen applies operations
/// in version order and reloads the playlist when it detects a gap.
class PlaylistScreen extends StatefulWidget {
  const PlaylistScreen({super.key, required this.playlistId});

  final String playlistId;

  @override
  State<PlaylistScreen> createState() => _PlaylistScreenState();
}

class _PlaylistScreenState extends State<PlaylistScreen> {
  Playlist? _playlist;
  Object? _error;
  StreamSubscription<Json>? _live;

  ApiClient get _api => context.read<ApiClient>();
  String get _base => '/playlists/${widget.playlistId}';

  @override
  void initState() {
    super.initState();
    _load();
    _live = context
        .read<Realtime>()
        .watch('playlist:${widget.playlistId}')
        .listen(_onMessage);
  }

  @override
  void dispose() {
    _live?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    final offline = context.read<OfflineStore>();
    try {
      final json = await _api.get(_base) as Json;
      await offline.savePlaylist(json);
      if (mounted) setState(() => _playlist = Playlist(json)..sortItems());
    } on ApiException catch (e) {
      final cached = offline.playlist(widget.playlistId);
      if (e.isOffline && cached != null) {
        offline.markOffline();
        if (mounted) setState(() => _playlist = Playlist(cached)..sortItems());
      } else if (mounted) {
        setState(() => _error = e);
      }
    }
  }

  void _onMessage(Json message) {
    switch (message['type']) {
      case 'playlist.op':
        _applyOp(message['data'] as Json);
      case 'playlist.updated':
        _load();
      case 'playlist.deleted':
        showMessage(context, 'This playlist was deleted');
        Navigator.pop(context);
      case 'reconnected':
        _load();
    }
  }

  /// Applies an operation coming from the server (our own answer or a broadcast).
  void _applyOp(Json op) {
    final playlist = _playlist;
    if (playlist == null) return;
    final version = op['version'] as int;
    if (version <= playlist.version) return; // already applied
    if (version > playlist.version + 1) {
      _load(); // we missed something: the server state wins
      return;
    }
    setState(() {
      playlist.items.removeWhere((i) => i.id == op['item_id']);
      if (op['kind'] != 'remove' && op['item'] != null) {
        playlist.items.add(PlaylistItem(op['item'] as Json));
      }
      playlist.sortItems();
      playlist.version = version;
    });
  }

  /// Sends an edit. Without network it is queued and applied to the local copy.
  Future<void> _edit(String method, String path, [Json? body]) async {
    final offline = context.read<OfflineStore>();
    try {
      final op = method == 'DELETE'
          ? await _api.delete(path)
          : await _api.post(path, body);
      if (op is Json) _applyOp(op);
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.isOffline) {
        await offline.enqueue(
          playlistId: widget.playlistId,
          method: method,
          path: path,
          body: body,
        );
        final cached = offline.playlist(widget.playlistId);
        if (cached != null && mounted) {
          setState(() => _playlist = Playlist(cached)..sortItems());
          showMessage(context, 'Offline: change saved, it will sync later');
        }
        return;
      }
      showMessage(context, e.message);
      if (e.status == 409)
        await _load(); // concurrent change: resync with the truth
    }
  }

  Future<void> _add() async {
    final track = await Navigator.push<Track>(
      context,
      page('track_search', const TrackSearchScreen()),
    );
    if (track == null) return;
    await _edit('POST', '$_base/items', {'track_id': track.id});
  }

  Future<void> _reorder(int oldIndex, int newIndex) async {
    final items = _playlist!.items;
    if (newIndex == oldIndex) return;
    final moved = items[oldIndex];
    setState(() {
      items.removeAt(oldIndex);
      items.insert(newIndex, moved);
    });
    final after = newIndex == 0 ? null : items[newIndex - 1].id;
    await _edit('POST', '$_base/items/${moved.id}/move', {
      'after_item_id': after,
    });
  }

  Future<void> _remove(PlaylistItem item) async {
    setState(() => _playlist!.items.remove(item));
    await _edit('DELETE', '$_base/items/${item.id}');
  }

  void _play(int index) {
    final tracks = _playlist!.items.map((i) => i.track).toList();
    context.read<PlayerController>().playQueue(
      tracks,
      index,
      from: 'playlist:${widget.playlistId}',
    );
  }

  Future<void> _menu(String action) async {
    final playlist = _playlist!;
    switch (action) {
      case 'members':
        final result = await Navigator.push(
          context,
          page(
            'playlist_members',
            MembersScreen(basePath: _base, isOwner: playlist.isOwner),
          ),
        );
        if (result == 'left' && mounted) Navigator.pop(context);
      case 'edit':
        final updated = await Navigator.push<Playlist>(
          context,
          page('playlist_form', PlaylistFormScreen(playlist: playlist)),
        );
        if (updated != null) await _load();
      case 'delete':
        final ok = await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Delete this playlist?'),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('No'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Delete'),
              ),
            ],
          ),
        );
        if (ok == true && mounted) {
          await attempt(context, () => _api.delete(_base));
          if (mounted) Navigator.pop(context);
        }
    }
  }

  @override
  Widget build(BuildContext context) {
    final playlist = _playlist;
    if (playlist == null) {
      return Scaffold(
        appBar: AppBar(),
        body: _error == null
            ? const Center(child: CircularProgressIndicator())
            : Center(child: Text(errorText(_error!))),
      );
    }
    return Scaffold(
      appBar: AppBar(
        title: Text(playlist.name),
        actions: [
          if (playlist.items.isNotEmpty)
            IconButton(
              tooltip: 'Play all',
              icon: const Icon(Icons.play_circle),
              onPressed: () => _play(0),
            ),
          PopupMenuButton<String>(
            onSelected: _menu,
            itemBuilder: (_) => [
              const PopupMenuItem(
                value: 'members',
                child: Text('Invited users'),
              ),
              if (playlist.isOwner)
                const PopupMenuItem(value: 'edit', child: Text('Settings')),
              if (playlist.isOwner)
                const PopupMenuItem(value: 'delete', child: Text('Delete')),
            ],
          ),
        ],
      ),
      floatingActionButton:
          playlist.canEdit && context.watch<OfflineStore>().online
          ? FloatingActionButton.extended(
              onPressed: _add,
              icon: const Icon(Icons.add),
              label: const Text('Add track'),
            )
          : null,
      body: ConstrainedPage(
        child: Column(
          children: [
            ListTile(
              leading: Avatar(playlist.owner, radius: 14),
              title: Text('by ${playlist.owner.displayName}'),
              subtitle: Text(
                [
                  playlist.visibility,
                  playlist.canEdit ? 'you can edit' : 'read only',
                  '${playlist.items.length} tracks',
                ].join(' · '),
              ),
            ),
            if (playlist.description.isNotEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: Text(playlist.description),
              ),
            const Divider(),
            Expanded(
              child: playlist.items.isEmpty
                  ? const EmptyState(
                      Icons.library_music_outlined,
                      'Empty playlist',
                    )
                  : ReorderableListView.builder(
                      buildDefaultDragHandles: false,
                      padding: const EdgeInsets.only(bottom: 96),
                      itemCount: playlist.items.length,
                      onReorderItem: playlist.canEdit ? _reorder : (_, _) {},
                      itemBuilder: (context, i) {
                        final item = playlist.items[i];
                        final tile = ListTile(
                          key: ValueKey(item.id),
                          leading: Cover(item.track.coverUrl),
                          title: Text(
                            item.track.title,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          subtitle: Text(item.track.artist),
                          onTap: () => _play(i),
                          trailing: playlist.canEdit
                              ? Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    IconButton(
                                      tooltip: 'Remove',
                                      icon: const Icon(
                                        Icons.remove_circle_outline,
                                      ),
                                      onPressed: () => _remove(item),
                                    ),
                                    ReorderableDragStartListener(
                                      index: i,
                                      child: const Icon(Icons.drag_handle),
                                    ),
                                  ],
                                )
                              : null,
                        );
                        return tile;
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
