import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/auth.dart';
import '../../core/config.dart';
import '../auth/register_screen.dart';
import '../auth/server_screen.dart';
import '../common.dart';
import 'friends_screen.dart';
import 'profile_edit_screen.dart';
import 'subscription_screen.dart';

class ProfileScreen extends StatelessWidget {
  const ProfileScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final me = auth.me;
    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: me == null
          ? const Center(child: CircularProgressIndicator())
          : ConstrainedPage(
              child: ListView(
                children: [
                  ListTile(
                    leading: CircleAvatar(
                      child: Text(
                        me.displayName.isEmpty ? '?' : me.displayName[0],
                      ),
                    ),
                    title: Text(
                      me.displayName,
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    subtitle: Text(me.email ?? 'No e-mail'),
                    trailing: Chip(
                      label: Text(me.isPremium ? 'Premium' : 'Free'),
                    ),
                  ),
                  const Divider(),
                  ListTile(
                    leading: const Icon(Icons.edit_outlined),
                    title: const Text('Edit profile'),
                    subtitle: const Text(
                      'Public, friends-only and private information, music tastes',
                    ),
                    onTap: () => Navigator.push(
                      context,
                      page('profile_edit', const ProfileEditScreen()),
                    ),
                  ),
                  ListTile(
                    leading: const Icon(Icons.workspace_premium_outlined),
                    title: const Text('Plan'),
                    subtitle: Text(
                      me.isPremium ? 'Premium: unlimited' : 'Free: limited',
                    ),
                    onTap: () => Navigator.push(
                      context,
                      page('subscription', const SubscriptionScreen()),
                    ),
                  ),
                  ListTile(
                    leading: const Icon(Icons.people_outline),
                    title: const Text('Friends'),
                    onTap: () => Navigator.push(
                      context,
                      page('friends', const FriendsScreen()),
                    ),
                  ),
                  const Divider(),
                  const _LinkedAccounts(),
                  const Divider(),
                  ListTile(
                    leading: const Icon(Icons.password),
                    title: Text(
                      me.hasPassword ? 'Change password' : 'Set a password',
                    ),
                    onTap: () => showDialog<void>(
                      context: context,
                      builder: (_) =>
                          _PasswordDialog(hasPassword: me.hasPassword),
                    ),
                  ),
                  ListTile(
                    leading: const Icon(Icons.dns_outlined),
                    title: const Text('Server'),
                    subtitle: Text(context.watch<AppConfig>().apiUrl),
                    onTap: () => Navigator.push(
                      context,
                      page('server', const ServerScreen()),
                    ),
                  ),
                  ListTile(
                    leading: const Icon(Icons.logout),
                    title: const Text('Log out'),
                    onTap: () => auth.logout(),
                  ),
                  ListTile(
                    leading: const Icon(Icons.phonelink_erase),
                    title: const Text('Log out of every device'),
                    onTap: () => auth.logout(everywhere: true),
                  ),
                ],
              ),
            ),
    );
  }
}

class _LinkedAccounts extends StatelessWidget {
  const _LinkedAccounts();

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final linked = auth.me?.linkedProviders ?? const [];
    Widget tile(String provider, IconData icon, String label) {
      final isLinked = linked.contains(provider);
      return ListTile(
        leading: Icon(icon),
        title: Text(label),
        subtitle: Text(isLinked ? 'Linked' : 'Not linked'),
        trailing: isLinked
            ? TextButton(
                onPressed: () => attempt(context, () => auth.unlink(provider)),
                child: const Text('Unlink'),
              )
            : FilledButton.tonal(
                onPressed: () => attempt(context, () => auth.link(provider)),
                child: const Text('Link'),
              ),
      );
    }

    return Column(
      children: [
        tile('google', Icons.g_mobiledata, 'Google'),
        if (BuildConfig.facebookEnabled)
          tile('facebook', Icons.facebook, 'Facebook'),
      ],
    );
  }
}

class _PasswordDialog extends StatefulWidget {
  const _PasswordDialog({required this.hasPassword});

  final bool hasPassword;

  @override
  State<_PasswordDialog> createState() => _PasswordDialogState();
}

class _PasswordDialogState extends State<_PasswordDialog> {
  final _form = GlobalKey<FormState>();
  final _current = TextEditingController();
  final _next = TextEditingController();

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    try {
      await context.read<AuthController>().changePassword(
        widget.hasPassword ? _current.text : null,
        _next.text,
      );
      if (mounted) {
        Navigator.pop(context);
        showMessage(context, 'Password saved. Other sessions were logged out.');
      }
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.hasPassword ? 'Change password' : 'Set a password'),
    content: Form(
      key: _form,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (widget.hasPassword)
            TextFormField(
              controller: _current,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'Current password'),
            ),
          TextFormField(
            controller: _next,
            obscureText: true,
            decoration: const InputDecoration(labelText: 'New password'),
            validator: passwordRule,
          ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Cancel'),
      ),
      FilledButton(onPressed: _save, child: const Text('Save')),
    ],
  );
}
