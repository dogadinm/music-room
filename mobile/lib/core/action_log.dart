import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'models.dart';

/// Sends UI actions that do not call the API (screen views, player buttons) to `/logs`,
/// in batches. Every API call is already logged by the back-end itself.
class ActionLogger extends NavigatorObserver {
  ActionLogger(this.api) {
    _timer = Timer.periodic(const Duration(seconds: 15), (_) => flush());
  }

  final ApiClient api;
  final List<Json> _pending = [];
  late final Timer _timer;

  void log(String action, [Json? details]) {
    _pending.add({
      'action': action,
      'details': details,
      'at': DateTime.now().toUtc().toIso8601String(),
    });
    if (_pending.length >= 20) flush();
  }

  Future<void> flush() async {
    if (_pending.isEmpty || api.tokens.access == null) return;
    final batch = List<Json>.from(_pending.take(50));
    try {
      await api.post('/logs', {'events': batch});
      _pending.removeRange(0, batch.length);
    } on ApiException catch (e) {
      if (!e.isOffline) {
        _pending.removeRange(0, batch.length); // do not retry bad batches
      }
    }
  }

  void dispose() => _timer.cancel();

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    final name = route.settings.name;
    if (name != null) log('screen.$name');
  }
}
