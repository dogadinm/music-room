import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/models.dart';
import 'profile/subscription_screen.dart';

/// Named route: the name is what the action log records (`screen.<name>`).
Route<T> page<T>(String name, Widget child) => MaterialPageRoute<T>(
  settings: RouteSettings(name: name),
  builder: (_) => child,
);

String errorText(Object error) =>
    error is ApiException ? error.message : 'Unexpected error';

void showMessage(BuildContext context, String text) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(text)));
}

/// Runs an action, shows API errors in a snackbar, returns null on failure.
/// A `premium_required` error offers to open the plan screen.
Future<T?> attempt<T>(BuildContext context, Future<T> Function() action) async {
  try {
    return await action();
  } catch (e) {
    if (!context.mounted) return null;
    if (e is ApiException && e.code == 'premium_required') {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          SnackBar(
            content: Text(e.message),
            action: SnackBarAction(
              label: 'Upgrade',
              onPressed: () => Navigator.push(
                context,
                page('subscription', const SubscriptionScreen()),
              ),
            ),
          ),
        );
    } else {
      showMessage(context, errorText(e));
    }
    return null;
  }
}

class Cover extends StatelessWidget {
  const Cover(this.url, {super.key, this.size = 48});

  final String? url;
  final double size;

  @override
  Widget build(BuildContext context) {
    final placeholder = Container(
      width: size,
      height: size,
      color: Theme.of(context).colorScheme.surfaceContainerHighest,
      child: Icon(Icons.music_note, size: size / 2),
    );
    return ClipRRect(
      borderRadius: BorderRadius.circular(6),
      child: url == null
          ? placeholder
          : Image.network(
              url!,
              width: size,
              height: size,
              fit: BoxFit.cover,
              errorBuilder: (_, _, _) => placeholder,
            ),
    );
  }
}

class Avatar extends StatelessWidget {
  const Avatar(this.user, {super.key, this.radius = 18});

  final UserSummary user;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final initial = user.displayName.isEmpty
        ? '?'
        : user.displayName[0].toUpperCase();
    return CircleAvatar(
      radius: radius,
      backgroundImage: user.avatarUrl == null
          ? null
          : NetworkImage(user.avatarUrl!),
      child: user.avatarUrl == null ? Text(initial) : null,
    );
  }
}

class EmptyState extends StatelessWidget {
  const EmptyState(this.icon, this.text, {super.key});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 48, color: Theme.of(context).colorScheme.outline),
          const SizedBox(height: 12),
          Text(text, textAlign: TextAlign.center),
        ],
      ),
    ),
  );
}

/// Loads data with a future, shows a spinner / error with retry / the content.
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder});

  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, VoidCallback reload)
  builder;

  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  late Future<T> _future = widget.load();

  void _reload() => setState(() => _future = widget.load());

  @override
  Widget build(BuildContext context) => FutureBuilder<T>(
    future: _future,
    builder: (context, snapshot) {
      if (snapshot.hasError) {
        return Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(errorText(snapshot.error!)),
              const SizedBox(height: 8),
              FilledButton.tonal(
                onPressed: _reload,
                child: const Text('Retry'),
              ),
            ],
          ),
        );
      }
      if (!snapshot.hasData) {
        return const Center(child: CircularProgressIndicator());
      }
      return widget.builder(context, snapshot.data as T, _reload);
    },
  );
}

/// Keeps forms readable on wide (web/tablet) screens.
class ConstrainedPage extends StatelessWidget {
  const ConstrainedPage({super.key, required this.child, this.maxWidth = 720});

  final Widget child;
  final double maxWidth;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.topCenter,
    child: ConstrainedBox(
      constraints: BoxConstraints(maxWidth: maxWidth),
      child: child,
    ),
  );
}

String licenseLabel(String license) => switch (license) {
  'everyone' => 'Everyone',
  'invited' => 'Invited only',
  'geo_time' => 'On site, during the event',
  _ => license,
};
