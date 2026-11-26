import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/auth.dart';
import '../../core/location.dart';
import '../../core/models.dart';
import '../../core/player.dart';
import '../../core/realtime.dart';
import '../common.dart';
import '../members_screen.dart';
import '../track_search_screen.dart';
import 'event_form_screen.dart';

/// Music Track Vote: live queue, votes and suggestions, pushed in real time.
class EventScreen extends StatefulWidget {
  const EventScreen({super.key, required this.eventId});

  final String eventId;

  @override
  State<EventScreen> createState() => _EventScreenState();
}

class _EventScreenState extends State<EventScreen> {
  EventDetail? _event;
  Queue? _queue;
  final Set<String> _myVotes = {};
  final Set<String> _pending = {};
  StreamSubscription<Json>? _live;
  Object? _error;

  ApiClient get _api => context.read<ApiClient>();
  String get _base => '/events/${widget.eventId}';

  @override
  void initState() {
    super.initState();
    _load();
    _live = context
        .read<Realtime>()
        .watch('event:${widget.eventId}')
        .listen(_onMessage);
  }

  @override
  void dispose() {
    _live?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final event = EventDetail(await _api.get(_base) as Json);
      final queue = Queue.fromJson(await _api.get('$_base/queue') as Json);
      if (!mounted) return;
      setState(() {
        _event = event;
        _setQueue(queue, fromServerForMe: true);
        _error = null;
      });
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  void _setQueue(Queue queue, {required bool fromServerForMe}) {
    if (fromServerForMe) {
      _myVotes
        ..clear()
        ..addAll(queue.tracks.where((t) => t.votedByMe).map((t) => t.id));
    }
    _queue = queue;
  }

  void _onMessage(Json message) {
    switch (message['type']) {
      case 'event.queue':
        // Broadcast snapshots carry no per-user data: keep our own votes.
        setState(
          () => _setQueue(
            Queue.fromJson(message['data'] as Json),
            fromServerForMe: false,
          ),
        );
      case 'event.updated':
        setState(() => _event = EventDetail(message['data'] as Json));
      case 'event.deleted':
        if (mounted) {
          showMessage(context, 'This event was deleted');
          Navigator.pop(context);
        }
      case 'reconnected':
        _load();
    }
  }

  Future<Json> _position() async =>
      _event!.voteLicense == 'geo_time' && !_event!.isOwner
      ? await currentPosition()
      : {};

  Future<void> _vote(EventTrack track) async {
    if (_pending.contains(track.id)) return;
    final voted = _myVotes.contains(track.id);
    setState(() => _pending.add(track.id));
    await attempt(context, () async {
      if (voted) {
        await _api.delete('$_base/tracks/${track.id}/vote');
        _myVotes.remove(track.id);
      } else {
        await _api.post('$_base/tracks/${track.id}/vote', await _position());
        _myVotes.add(track.id);
      }
    });
    if (mounted) setState(() => _pending.remove(track.id));
  }

  Future<void> _suggest() async {
    final track = await Navigator.push<Track>(
      context,
      page('track_search', const TrackSearchScreen(title: 'Suggest a track')),
    );
    if (track == null || !mounted) return;
    final result = await attempt(context, () async {
      return await _api.post('$_base/tracks', {
        'track_id': track.id,
        ...await _position(),
      });
    });
    if (result != null && mounted) {
      _myVotes.add(((result as Json)['track'] as Json)['id'] as String);
      showMessage(
        context,
        result['changed'] == true ? 'Suggested!' : 'Already queued: voted',
      );
    }
  }

  /// Owner only: finish the current track and start the most voted one.
  Future<EventTrack?> _next() async {
    final queue = Queue.fromJson(
      await _api.post('$_base/next', {
        'expected_current_id': _queue?.nowPlaying?.id,
      }) as Json,
    );
    if (mounted) setState(() => _setQueue(queue, fromServerForMe: true));
    return queue.nowPlaying;
  }

  /// Owner only: this device plays the event (previews), chaining the most voted tracks.
  Future<void> _host() async {
    final player = context.read<PlayerController>();
    Future<void> playNext() async {
      try {
        final now = await _next();
        if (now == null) {
          await player.stop();
        } else {
          await player.playSingle(
            now.track,
            from: 'event:${widget.eventId}',
            onFinished: playNext,
          );
        }
      } on ApiException catch (e) {
        if (e.code == 'stale_current_track') {
          await _load(); // someone else skipped: resync and keep going
        } else if (mounted) {
          showMessage(context, e.message);
        }
      }
    }

    final current = _queue?.nowPlaying;
    if (current == null) {
      await playNext();
    } else {
      await player.playSingle(
        current.track,
        from: 'event:${widget.eventId}',
        onFinished: playNext,
      );
    }
  }

  Future<void> _menu(String action) async {
    final event = _event!;
    switch (action) {
      case 'members':
        final result = await Navigator.push(
          context,
          page(
            'event_members',
            MembersScreen(basePath: _base, isOwner: event.isOwner),
          ),
        );
        if (result == 'left' && mounted) Navigator.pop(context);
      case 'edit':
        final updated = await Navigator.push<EventDetail>(
          context,
          page('event_form', EventFormScreen(event: event)),
        );
        if (updated != null) setState(() => _event = updated);
      case 'beacon':
        final beacon = await attempt(context, () => _api.post('$_base/beacon'));
        if (beacon == null || !mounted) return;
        await showDialog<void>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Event beacon'),
            content: SelectableText(
              'Configure an iBeacon (or a beacon simulator app) at the venue:\n\n'
              'UUID: ${(beacon as Json)['uuid']}\n'
              'Major: ${beacon['major']}\n'
              'Minor: ${beacon['minor']}\n\n'
              'People nearby with the app will see this event.',
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context),
                child: const Text('OK'),
              ),
            ],
          ),
        );
      case 'delete':
        final ok = await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Delete this event?'),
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
          final done = await attempt(context, () => _api.delete(_base));
          if (done != null || mounted) {
            if (mounted) Navigator.pop(context);
          }
        }
    }
  }

  @override
  Widget build(BuildContext context) {
    final event = _event;
    if (event == null) {
      return Scaffold(
        appBar: AppBar(),
        body: _error == null
            ? const Center(child: CircularProgressIndicator())
            : Center(child: Text(errorText(_error!))),
      );
    }
    final queue = _queue;
    final meId = context.watch<AuthController>().me?.id;
    return Scaffold(
      appBar: AppBar(
        title: Text(event.name),
        actions: [
          PopupMenuButton<String>(
            onSelected: _menu,
            itemBuilder: (_) => [
              const PopupMenuItem(
                value: 'members',
                child: Text('Invited users'),
              ),
              if (event.isOwner)
                const PopupMenuItem(value: 'edit', child: Text('Edit')),
              if (event.isOwner)
                const PopupMenuItem(value: 'delete', child: Text('Delete')),
            ],
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _suggest,
        icon: const Icon(Icons.add),
        label: const Text('Suggest'),
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: ConstrainedPage(
          child: ListView(
            padding: const EdgeInsets.only(bottom: 96),
            children: [
              _InfoCard(event: event),
              _NowPlaying(
                track: queue?.nowPlaying,
                isOwner: event.isOwner,
                onHost: _host,
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
                child: Text(
                  'Up next · most voted first',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
              ),
              if (queue == null || queue.tracks.isEmpty)
                const EmptyState(
                  Icons.queue_music,
                  'Nothing queued: suggest the first track!',
                ),
              for (final (i, t)
                  in (queue?.tracks ?? const <EventTrack>[]).indexed)
                ListTile(
                  key: ValueKey(t.id),
                  leading: Stack(
                    alignment: Alignment.center,
                    children: [
                      Cover(t.track.coverUrl),
                      if (i < 3)
                        Positioned(
                          right: 0,
                          bottom: 0,
                          child: CircleAvatar(
                            radius: 9,
                            child: Text(
                              '${i + 1}',
                              style: const TextStyle(fontSize: 10),
                            ),
                          ),
                        ),
                    ],
                  ),
                  title: Text(
                    t.track.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    t.track.artist,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        '${t.score}',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      IconButton(
                        tooltip: _myVotes.contains(t.id)
                            ? 'Remove my vote'
                            : 'Vote',
                        isSelected: _myVotes.contains(t.id),
                        icon: const Icon(Icons.thumb_up_outlined),
                        selectedIcon: const Icon(Icons.thumb_up),
                        onPressed: _pending.contains(t.id)
                            ? null
                            : () => _vote(t),
                      ),
                      if (event.isOwner || t.suggestedBy == meId)
                        IconButton(
                          tooltip: 'Remove from queue',
                          icon: const Icon(Icons.delete_outline),
                          onPressed: () => attempt(
                            context,
                            () => _api.delete('$_base/tracks/${t.id}'),
                          ),
                        ),
                    ],
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _InfoCard extends StatelessWidget {
  const _InfoCard({required this.event});

  final EventDetail event;

  @override
  Widget build(BuildContext context) => Card(
    margin: const EdgeInsets.all(12),
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Avatar(event.owner, radius: 14),
              const SizedBox(width: 8),
              Expanded(child: Text('Hosted by ${event.owner.displayName}')),
            ],
          ),
          if (event.description.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(event.description),
          ],
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 4,
            children: [
              Chip(
                avatar: Icon(
                  event.visibility == 'private'
                      ? Icons.lock_outline
                      : Icons.public,
                  size: 16,
                ),
                label: Text(event.visibility),
              ),
              Chip(
                avatar: const Icon(Icons.how_to_vote, size: 16),
                label: Text(licenseLabel(event.voteLicense)),
              ),
              for (final g in event.genres) Chip(label: Text(g)),
            ],
          ),
          if (event.address.isNotEmpty)
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.place_outlined),
              title: Text(event.address),
            ),
          if (event.voteLicense == 'geo_time' && event.voteStartsAt != null)
            Text(
              'Votes open on site from ${TimeOfDay.fromDateTime(event.voteStartsAt!).format(context)} '
              'to ${TimeOfDay.fromDateTime(event.voteEndsAt!).format(context)} '
              '(${event.radiusM} m around the venue)',
            ),
        ],
      ),
    ),
  );
}

class _NowPlaying extends StatelessWidget {
  const _NowPlaying({
    required this.track,
    required this.isOwner,
    required this.onHost,
  });

  final EventTrack? track;
  final bool isOwner;
  final VoidCallback onHost;

  @override
  Widget build(BuildContext context) {
    final t = track;
    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 12),
      color: Theme.of(context).colorScheme.primaryContainer,
      child: ListTile(
        leading: Cover(t?.track.coverUrl),
        title: Text(t == null ? 'Nothing playing' : t.track.title),
        subtitle: Text(
          t == null
              ? 'Most voted track plays next'
              : 'Now playing · ${t.track.artist}',
        ),
        trailing: isOwner
            ? FilledButton.icon(
                onPressed: onHost,
                icon: const Icon(Icons.speaker),
                label: Text(t == null ? 'Start' : 'Play here'),
              )
            : null,
      ),
    );
  }
}
