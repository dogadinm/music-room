import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/auth.dart';
import '../../core/models.dart';
import '../common.dart';

/// Free (limited) vs premium (unlimited) plans. Payment is simulated (bonus VI.3).
class SubscriptionScreen extends StatefulWidget {
  const SubscriptionScreen({super.key});

  @override
  State<SubscriptionScreen> createState() => _SubscriptionScreenState();
}

class _SubscriptionScreenState extends State<SubscriptionScreen> {
  Json? _data;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final data = await attempt(
      context,
      () => context.read<ApiClient>().get('/me/subscription'),
    );
    if (data != null && mounted) setState(() => _data = data as Json);
  }

  Future<void> _switch(String plan) async {
    final api = context.read<ApiClient>();
    final auth = context.read<AuthController>();
    if (plan == 'premium') {
      final ok = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Go premium'),
          content: const Text(
            'Unlimited playlists, events and friends controlling your devices.\n\n'
            '4.99 €/month. (Demo: no payment is taken.)',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Subscribe'),
            ),
          ],
        ),
      );
      if (ok != true) return;
    }
    if (!mounted) return;
    final data = await attempt(
      context,
      () => api.put('/me/subscription', {'plan': plan}),
    );
    if (data != null) {
      await auth.refreshMe();
      if (mounted) setState(() => _data = data as Json);
    }
  }

  String _limit(Object? v) => v == null ? 'Unlimited' : '$v';

  @override
  Widget build(BuildContext context) {
    final data = _data;
    return Scaffold(
      appBar: AppBar(title: const Text('Plan')),
      body: data == null
          ? const Center(child: CircularProgressIndicator())
          : ConstrainedPage(
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  for (final plan in ['free', 'premium'])
                    Card(
                      color: data['plan'] == plan
                          ? Theme.of(context).colorScheme.primaryContainer
                          : null,
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Text(
                                  plan == 'free' ? 'Free' : 'Premium',
                                  style: Theme.of(context).textTheme.titleLarge,
                                ),
                                const Spacer(),
                                if (data['plan'] == plan)
                                  const Chip(label: Text('Current plan'))
                                else
                                  FilledButton(
                                    onPressed: () => _switch(plan),
                                    child: Text(
                                      plan == 'premium'
                                          ? 'Upgrade'
                                          : 'Downgrade',
                                    ),
                                  ),
                              ],
                            ),
                            const SizedBox(height: 8),
                            if (plan == 'free') ...[
                              const Text(
                                '• Vote and edit in any event or playlist',
                              ),
                              const Text('• 3 own playlists, 3 own events'),
                              const Text(
                                '• 1 friend per device for music control',
                              ),
                            ] else ...[
                              const Text('• Everything in Free'),
                              const Text('• Unlimited playlists and events'),
                              const Text(
                                '• Unlimited friends controlling your devices',
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
                  const SizedBox(height: 16),
                  Text('Usage', style: Theme.of(context).textTheme.titleMedium),
                  ListTile(
                    title: const Text('Playlists'),
                    trailing: Text(
                      '${(data['usage'] as Json)['playlists']} / '
                      '${_limit((data['limits'] as Json)['playlists'])}',
                    ),
                  ),
                  ListTile(
                    title: const Text('Events'),
                    trailing: Text(
                      '${(data['usage'] as Json)['events']} / '
                      '${_limit((data['limits'] as Json)['events'])}',
                    ),
                  ),
                  ListTile(
                    title: const Text('Friends per device'),
                    trailing: Text(
                      _limit((data['limits'] as Json)['delegates_per_device']),
                    ),
                  ),
                ],
              ),
            ),
    );
  }
}
