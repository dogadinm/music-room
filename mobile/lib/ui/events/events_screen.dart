import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/models.dart';
import '../common.dart';
import 'event_form_screen.dart';
import 'event_screen.dart';
import 'nearby_screen.dart';

class EventsScreen extends StatefulWidget {
  const EventsScreen({super.key});

  @override
  State<EventsScreen> createState() => _EventsScreenState();
}

class _EventsScreenState extends State<EventsScreen> {
  String _scope = 'all';
  int _reload = 0;

  Future<void> _open(String id) async {
    await Navigator.push(context, page('event', EventScreen(eventId: id)));
    setState(() => _reload++);
  }

  Future<void> _create() async {
    final created = await Navigator.push<EventDetail>(
      context,
      page('event_form', const EventFormScreen()),
    );
    if (created != null) await _open(created.id);
  }

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    return Scaffold(
      appBar: AppBar(
        title: const Text('Events'),
        actions: [
          IconButton(
            tooltip: 'Nearby events',
            icon: const Icon(Icons.radar),
            onPressed: () =>
                Navigator.push(context, page('nearby', const NearbyScreen())),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _create,
        icon: const Icon(Icons.add),
        label: const Text('New event'),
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
                    ButtonSegment(value: 'invited', label: Text('Invited')),
                  ],
                  selected: {_scope},
                  onSelectionChanged: (s) => setState(() => _scope = s.first),
                ),
              ),
            ),
            Expanded(
              child: Loader<List<EventSummary>>(
                key: ValueKey('$_scope$_reload'),
                load: () async => [
                  for (final e in await api.get(
                    '/events',
                    query: {'scope': _scope},
                  ) as List)
                    EventSummary.fromJson(e as Json),
                ],
                builder: (context, events, reload) => events.isEmpty
                    ? const EmptyState(
                        Icons.celebration_outlined,
                        'No events here yet',
                      )
                    : RefreshIndicator(
                        onRefresh: () async => reload(),
                        child: ListView.builder(
                          itemCount: events.length,
                          itemBuilder: (context, i) {
                            final e = events[i];
                            return ListTile(
                              leading: Icon(
                                e.visibility == 'private'
                                    ? Icons.lock_outline
                                    : Icons.public,
                              ),
                              title: Text(e.name),
                              subtitle: Text(
                                'by ${e.owner.displayName} · '
                                'votes: ${licenseLabel(e.voteLicense)}',
                              ),
                              trailing: e.myRole == null
                                  ? null
                                  : Chip(label: Text(e.myRole!)),
                              onTap: () => _open(e.id),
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
