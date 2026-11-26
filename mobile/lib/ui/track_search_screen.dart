import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/api.dart';
import '../core/models.dart';
import '../core/player.dart';
import 'common.dart';

/// Search the catalog; returns the chosen [Track] with `Navigator.pop`.
class TrackSearchScreen extends StatefulWidget {
  const TrackSearchScreen({super.key, this.title = 'Add a track'});

  final String title;

  @override
  State<TrackSearchScreen> createState() => _TrackSearchScreenState();
}

class _TrackSearchScreenState extends State<TrackSearchScreen> {
  final _query = TextEditingController();
  Timer? _debounce;
  List<Track> _results = [];
  bool _loading = false;

  void _onChanged(String q) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), () => _search(q));
  }

  Future<void> _search(String q) async {
    if (q.trim().isEmpty) return;
    setState(() => _loading = true);
    final data = await attempt(
      context,
      () => context.read<ApiClient>().get(
        '/music/search',
        query: {'q': q.trim()},
      ),
    );
    if (!mounted) return;
    setState(() {
      _loading = false;
      if (data != null) {
        _results = [for (final t in data as List) Track.fromJson(t as Json)];
      }
    });
  }

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: TextField(
        controller: _query,
        autofocus: true,
        onChanged: _onChanged,
        onSubmitted: _search,
        decoration: InputDecoration(
          hintText: widget.title,
          border: InputBorder.none,
        ),
      ),
    ),
    body: ConstrainedPage(
      child: _loading
          ? const Center(child: CircularProgressIndicator())
          : _results.isEmpty
          ? const EmptyState(Icons.search, 'Search by title or artist')
          : ListView.builder(
              itemCount: _results.length,
              itemBuilder: (context, i) {
                final t = _results[i];
                return ListTile(
                  leading: Cover(t.coverUrl),
                  title: Text(
                    t.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(t.artist),
                  trailing: IconButton(
                    tooltip: 'Preview',
                    icon: const Icon(Icons.play_circle_outline),
                    onPressed: () =>
                        context.read<PlayerController>().playSingle(t),
                  ),
                  onTap: () => Navigator.pop(context, t),
                );
              },
            ),
    ),
  );
}
