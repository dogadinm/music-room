import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/beacons.dart';
import '../../core/location.dart';
import '../../core/models.dart';
import '../common.dart';
import 'event_screen.dart';

/// Events around me: iBeacons of events (Android) and geofencing (every platform).
class NearbyScreen extends StatefulWidget {
  const NearbyScreen({super.key});

  @override
  State<NearbyScreen> createState() => _NearbyScreenState();
}

class _NearbyScreenState extends State<NearbyScreen> {
  List<EventDetail> _around = [];
  final List<EventDetail> _beaconEvents = [];
  bool _locating = false;
  bool _scanning = false;
  StreamSubscription<IBeacon>? _scan;

  ApiClient get _api => context.read<ApiClient>();

  @override
  void initState() {
    super.initState();
    _searchAround();
    if (beaconScanSupported) _scanBeacons();
  }

  @override
  void dispose() {
    _scan?.cancel();
    super.dispose();
  }

  Future<void> _searchAround() async {
    setState(() => _locating = true);
    await attempt(context, () async {
      final pos = await currentPosition();
      final data = await _api.get(
        '/nearby/events',
        query: {...pos, 'radius_m': 5000},
      ) as List;
      if (mounted)
        setState(
          () => _around = [for (final e in data) EventDetail(e as Json)],
        );
    });
    if (mounted) setState(() => _locating = false);
  }

  void _scanBeacons() {
    setState(() => _scanning = true);
    _scan?.cancel();
    _scan = scanBeacons().listen(
      (beacon) async {
        try {
          final event = EventDetail(
            await _api.get(
              '/beacons/resolve',
              query: {
                'uuid': beacon.uuid,
                'major': beacon.major,
                'minor': beacon.minor,
              },
            ) as Json,
          );
          if (!mounted || _beaconEvents.any((e) => e.id == event.id)) return;
          setState(() => _beaconEvents.add(event));
          showMessage(context, 'You are near "${event.name}"');
        } on ApiException {
          // a beacon that is not ours, or a private event
        }
      },
      onError: (Object e) {
        if (mounted) showMessage(context, errorText(e));
      },
      onDone: () {
        if (mounted) setState(() => _scanning = false);
      },
    );
  }

  Widget _eventCard(EventDetail e, {required bool viaBeacon}) => Card(
    child: ListTile(
      leading: Icon(viaBeacon ? Icons.bluetooth_searching : Icons.place),
      title: Text(e.name),
      subtitle: Text(
        [
          if (e.distanceM != null) '${e.distanceM} m',
          if (e.address.isNotEmpty) e.address,
          if (e.genres.isNotEmpty) e.genres.join(', '),
          'votes: ${licenseLabel(e.voteLicense)}',
        ].join('\n'),
      ),
      isThreeLine: true,
      trailing: const Icon(Icons.chevron_right),
      onTap: () =>
          Navigator.push(context, page('event', EventScreen(eventId: e.id))),
    ),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Nearby events')),
    body: ConstrainedPage(
      child: RefreshIndicator(
        onRefresh: _searchAround,
        child: ListView(
          padding: const EdgeInsets.all(12),
          children: [
            Row(
              children: [
                Text('Beacons', style: Theme.of(context).textTheme.titleMedium),
                const Spacer(),
                if (beaconScanSupported)
                  _scanning
                      ? const SizedBox.square(
                          dimension: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : TextButton(
                          onPressed: _scanBeacons,
                          child: const Text('Scan again'),
                        ),
              ],
            ),
            if (!beaconScanSupported)
              const Text('Beacon detection is available in the Android app.')
            else if (_beaconEvents.isEmpty)
              Text(
                _scanning ? 'Looking for event beacons...' : 'No beacon around',
              ),
            for (final e in _beaconEvents) _eventCard(e, viaBeacon: true),
            const SizedBox(height: 24),
            Row(
              children: [
                Text(
                  'Within 5 km',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                const Spacer(),
                if (_locating)
                  const SizedBox.square(
                    dimension: 20,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
              ],
            ),
            if (!_locating && _around.isEmpty)
              const Text('No public event around you'),
            for (final e in _around) _eventCard(e, viaBeacon: false),
          ],
        ),
      ),
    ),
  );
}
