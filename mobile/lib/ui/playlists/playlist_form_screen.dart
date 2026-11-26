import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/models.dart';
import '../common.dart';

/// Create or edit a playlist: visibility and edit license.
class PlaylistFormScreen extends StatefulWidget {
  const PlaylistFormScreen({super.key, this.playlist});

  final Playlist? playlist;

  @override
  State<PlaylistFormScreen> createState() => _PlaylistFormScreenState();
}

class _PlaylistFormScreenState extends State<PlaylistFormScreen> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.playlist?.name);
  late final _description = TextEditingController(
    text: widget.playlist?.description,
  );
  late String _visibility = widget.playlist?.visibility ?? 'public';
  late String _license = widget.playlist?.editLicense ?? 'everyone';

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    final api = context.read<ApiClient>();
    final body = {
      'name': _name.text.trim(),
      'description': _description.text.trim(),
      'visibility': _visibility,
      'edit_license': _license,
    };
    final saved = await attempt(
      context,
      () => widget.playlist == null
          ? api.post('/playlists', body)
          : api.patch('/playlists/${widget.playlist!.id}', body),
    );
    if (saved != null && mounted)
      Navigator.pop(context, Playlist(saved as Json));
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(
        widget.playlist == null ? 'New playlist' : 'Playlist settings',
      ),
    ),
    body: Form(
      key: _form,
      child: ConstrainedPage(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            TextFormField(
              controller: _name,
              decoration: const InputDecoration(labelText: 'Name'),
              validator: (v) =>
                  v == null || v.trim().isEmpty ? 'Required' : null,
            ),
            TextFormField(
              controller: _description,
              maxLines: 3,
              decoration: const InputDecoration(labelText: 'Description'),
            ),
            const SizedBox(height: 16),
            SwitchListTile(
              title: const Text('Private playlist'),
              subtitle: const Text('Only invited users can see it'),
              value: _visibility == 'private',
              onChanged: (v) =>
                  setState(() => _visibility = v ? 'private' : 'public'),
            ),
            SwitchListTile(
              title: const Text('Only invited users can edit'),
              subtitle: const Text(
                'Otherwise everyone who can see it can edit',
              ),
              value: _license == 'invited',
              onChanged: (v) =>
                  setState(() => _license = v ? 'invited' : 'everyone'),
            ),
            const SizedBox(height: 24),
            FilledButton(onPressed: _save, child: const Text('Save')),
          ],
        ),
      ),
    ),
  );
}
