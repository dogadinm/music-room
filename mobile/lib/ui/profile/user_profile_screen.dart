import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/models.dart';
import '../common.dart';

/// Another user's profile, as filtered by the server for the caller.
class UserProfileScreen extends StatelessWidget {
  const UserProfileScreen({super.key, required this.userId});

  final String userId;

  @override
  Widget build(BuildContext context) {
    final api = context.read<ApiClient>();
    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: Loader<Profile>(
        load: () async => Profile(await api.get('/users/$userId') as Json),
        builder: (context, p, reload) {
          Widget section(String title, Json data) {
            final entries = data.entries.where(
              (e) => e.value != null && '${e.value}'.isNotEmpty,
            );
            if (entries.isEmpty) return const SizedBox.shrink();
            return Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: Theme.of(context).textTheme.titleMedium),
                    const SizedBox(height: 8),
                    for (final e in entries)
                      Text(
                        '${e.key.replaceAll('_', ' ')}: '
                        '${e.value is List ? (e.value as List).join(', ') : e.value}',
                      ),
                  ],
                ),
              ),
            );
          }

          final action = switch (p.relation) {
            'none' => FilledButton.icon(
              icon: const Icon(Icons.person_add),
              label: const Text('Add friend'),
              onPressed: () async {
                await attempt(
                  context,
                  () => api.post('/friends/requests', {'user_id': userId}),
                );
                reload();
              },
            ),
            'request_received' => FilledButton.icon(
              icon: const Icon(Icons.check),
              label: const Text('Accept friend request'),
              onPressed: () async {
                await attempt(
                  context,
                  () => api.post('/friends/requests', {'user_id': userId}),
                );
                reload();
              },
            ),
            'request_sent' => const Chip(label: Text('Request sent')),
            'friend' => OutlinedButton.icon(
              icon: const Icon(Icons.person_remove),
              label: const Text('Remove friend'),
              onPressed: () async {
                await attempt(context, () => api.delete('/friends/$userId'));
                reload();
              },
            ),
            _ => const SizedBox.shrink(),
          };

          return ConstrainedPage(
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Center(
                  child: Avatar(
                    UserSummary(
                      id: userId,
                      displayName: p.displayName,
                      avatarUrl: p.publicInfo['avatar_url'] as String?,
                    ),
                    radius: 40,
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  p.displayName,
                  textAlign: TextAlign.center,
                  style: Theme.of(context).textTheme.headlineSmall,
                ),
                const SizedBox(height: 12),
                Center(child: action),
                const SizedBox(height: 16),
                section('Public', p.publicInfo),
                section('Music', p.musicPreferences),
                if (p.raw['friends_info'] != null)
                  section('Friends only', p.friendsInfo),
                if (p.raw['private_info'] != null)
                  section('Private', p.privateInfo),
                if (p.relation != 'friend' && p.relation != 'self')
                  const Padding(
                    padding: EdgeInsets.all(8),
                    child: Text(
                      'Become friends to see more.',
                      textAlign: TextAlign.center,
                    ),
                  ),
              ],
            ),
          );
        },
      ),
    );
  }
}
