import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/auth.dart';
import '../../core/models.dart';
import '../common.dart';

/// Edits the four profile sections, each with its own audience.
class ProfileEditScreen extends StatelessWidget {
  const ProfileEditScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Edit profile')),
    body: Loader<Profile>(
      load: () async =>
          Profile(await context.read<ApiClient>().get('/me/profile') as Json),
      builder: (context, profile, _) => _ProfileForm(profile: profile),
    ),
  );
}

class _ProfileForm extends StatefulWidget {
  const _ProfileForm({required this.profile});

  final Profile profile;

  @override
  State<_ProfileForm> createState() => _ProfileFormState();
}

class _ProfileFormState extends State<_ProfileForm> {
  late final Map<String, TextEditingController> _c;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    final p = widget.profile;
    String s(Json section, String key) => '${section[key] ?? ''}';
    List<String> l(Json section, String key) =>
        List<String>.from(section[key] as List? ?? []);
    _c = {
      'display_name': TextEditingController(text: p.displayName),
      'bio': TextEditingController(text: s(p.publicInfo, 'bio')),
      'city': TextEditingController(text: s(p.publicInfo, 'city')),
      'avatar_url': TextEditingController(text: s(p.publicInfo, 'avatar_url')),
      'real_name': TextEditingController(text: s(p.friendsInfo, 'real_name')),
      'birthday': TextEditingController(text: s(p.friendsInfo, 'birthday')),
      'contact': TextEditingController(text: s(p.friendsInfo, 'contact')),
      'phone': TextEditingController(text: s(p.privateInfo, 'phone')),
      'address': TextEditingController(text: s(p.privateInfo, 'address')),
      'notes': TextEditingController(text: s(p.privateInfo, 'notes')),
      'genres': TextEditingController(
        text: l(p.musicPreferences, 'genres').join(', '),
      ),
      'artists': TextEditingController(
        text: l(p.musicPreferences, 'artists').join(', '),
      ),
    };
  }

  String? _v(String key) {
    final text = _c[key]!.text.trim();
    return text.isEmpty ? null : text;
  }

  List<String> _list(String key) => _c[key]!.text
      .split(',')
      .map((e) => e.trim())
      .where((e) => e.isNotEmpty)
      .toList();

  Future<void> _save() async {
    setState(() => _saving = true);
    final api = context.read<ApiClient>();
    final auth = context.read<AuthController>();
    final ok = await attempt(context, () async {
      await api.patch('/me/profile', {
        'display_name': _v('display_name'),
        'public_info': {
          'bio': _v('bio'),
          'city': _v('city'),
          'avatar_url': _v('avatar_url'),
        },
        'friends_info': {
          'real_name': _v('real_name'),
          'birthday': _v('birthday'),
          'contact': _v('contact'),
        },
        'private_info': {
          'phone': _v('phone'),
          'address': _v('address'),
          'notes': _v('notes'),
        },
        'music_preferences': {
          'genres': _list('genres'),
          'artists': _list('artists'),
        },
      });
      await auth.refreshMe();
      return true;
    });
    if (!mounted) return;
    setState(() => _saving = false);
    if (ok == true) {
      showMessage(context, 'Profile saved');
      Navigator.pop(context);
    }
  }

  Widget _field(String key, String label, {String? hint}) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: TextField(
      controller: _c[key],
      decoration: InputDecoration(labelText: label, hintText: hint),
    ),
  );

  Widget _section(
    IconData icon,
    String title,
    String audience,
    List<Widget> fields,
  ) => Card(
    margin: const EdgeInsets.only(bottom: 16),
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, size: 20),
              const SizedBox(width: 8),
              Text(title, style: Theme.of(context).textTheme.titleMedium),
            ],
          ),
          Text(audience, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 12),
          ...fields,
        ],
      ),
    ),
  );

  @override
  Widget build(BuildContext context) => ConstrainedPage(
    child: ListView(
      padding: const EdgeInsets.all(16),
      children: [
        _field('display_name', 'Display name'),
        _section(Icons.public, 'Public', 'Visible to everyone', [
          _field('bio', 'Bio'),
          _field('city', 'City'),
          _field('avatar_url', 'Avatar URL', hint: 'https://...'),
        ]),
        _section(Icons.group, 'Friends only', 'Visible to your friends', [
          _field('real_name', 'Real name'),
          _field('birthday', 'Birthday', hint: 'YYYY-MM-DD'),
          _field('contact', 'Contact', hint: 'Instagram, Discord...'),
        ]),
        _section(Icons.lock, 'Private', 'Only you can see this', [
          _field('phone', 'Phone'),
          _field('address', 'Address'),
          _field('notes', 'Notes'),
        ]),
        _section(
          Icons.library_music,
          'Music preferences',
          'Visible to everyone',
          [
            _field('genres', 'Genres', hint: 'house, jazz, rap'),
            _field('artists', 'Favourite artists', hint: 'comma separated'),
          ],
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: const Text('Save'),
        ),
      ],
    ),
  );
}
