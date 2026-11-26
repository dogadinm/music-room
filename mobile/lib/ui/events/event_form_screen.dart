import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/location.dart';
import '../../core/models.dart';
import '../common.dart';

/// Create or edit an event: visibility and vote license (everyone / invited / geo_time).
class EventFormScreen extends StatefulWidget {
  const EventFormScreen({super.key, this.event});

  final EventDetail? event;

  @override
  State<EventFormScreen> createState() => _EventFormScreenState();
}

class _EventFormScreenState extends State<EventFormScreen> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(text: widget.event?.name);
  late final _description = TextEditingController(
    text: widget.event?.description,
  );
  late final _address = TextEditingController(text: widget.event?.address);
  late final _genres = TextEditingController(
    text: widget.event?.genres.join(', '),
  );
  late final _radius = TextEditingController(
    text: '${widget.event?.radiusM ?? 200}',
  );
  late String _visibility = widget.event?.visibility ?? 'public';
  late String _license = widget.event?.voteLicense ?? 'everyone';
  late double? _lat = widget.event?.latitude;
  late double? _lng = widget.event?.longitude;
  late DateTime? _start = widget.event?.voteStartsAt;
  late DateTime? _end = widget.event?.voteEndsAt;

  Future<void> _useMyLocation() async {
    final pos = await attempt(context, currentPosition);
    if (pos != null && mounted) {
      setState(() {
        _lat = (pos['latitude'] as num).toDouble();
        _lng = (pos['longitude'] as num).toDouble();
      });
    }
  }

  Future<DateTime?> _pick(DateTime? initial) async {
    final now = DateTime.now();
    final date = await showDatePicker(
      context: context,
      initialDate: initial ?? now,
      firstDate: now.subtract(const Duration(days: 1)),
      lastDate: now.add(const Duration(days: 365)),
    );
    if (date == null || !mounted) return null;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(initial ?? now),
    );
    if (time == null) return null;
    return DateTime(date.year, date.month, date.day, time.hour, time.minute);
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    if (_license == 'geo_time' &&
        (_lat == null || _start == null || _end == null)) {
      showMessage(context, 'Set the location and the voting time window');
      return;
    }
    final body = {
      'name': _name.text.trim(),
      'description': _description.text.trim(),
      'address': _address.text.trim(),
      'genres': _genres.text
          .split(',')
          .map((g) => g.trim())
          .where((g) => g.isNotEmpty)
          .toList(),
      'visibility': _visibility,
      'vote_license': _license,
      'latitude': _lat,
      'longitude': _lng,
      'radius_m': _lat == null ? null : int.tryParse(_radius.text) ?? 200,
      'vote_starts_at': _start?.toUtc().toIso8601String(),
      'vote_ends_at': _end?.toUtc().toIso8601String(),
    };
    final api = context.read<ApiClient>();
    final saved = await attempt(
      context,
      () => widget.event == null
          ? api.post('/events', body)
          : api.patch('/events/${widget.event!.id}', body),
    );
    if (saved != null && mounted) {
      Navigator.pop(context, EventDetail(saved as Json));
    }
  }

  String _fmt(DateTime? d) => d == null
      ? 'Not set'
      : '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')} '
            '${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(widget.event == null ? 'New event' : 'Edit event'),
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
            TextFormField(
              controller: _address,
              decoration: const InputDecoration(
                labelText: 'Address / how to get there',
              ),
            ),
            TextFormField(
              controller: _genres,
              decoration: const InputDecoration(
                labelText: 'Music genres',
                hintText: 'house, disco',
              ),
            ),
            const SizedBox(height: 16),
            SwitchListTile(
              title: const Text('Private event'),
              subtitle: const Text('Only invited users can find it and vote'),
              value: _visibility == 'private',
              onChanged: (v) =>
                  setState(() => _visibility = v ? 'private' : 'public'),
            ),
            const SizedBox(height: 8),
            Text('Who can vote', style: Theme.of(context).textTheme.titleSmall),
            RadioGroup<String>(
              groupValue: _license,
              onChanged: (v) => setState(() => _license = v!),
              child: const Column(
                children: [
                  RadioListTile(
                    value: 'everyone',
                    title: Text('Everyone who can see the event'),
                  ),
                  RadioListTile(
                    value: 'invited',
                    title: Text('Invited users only'),
                  ),
                  RadioListTile(
                    value: 'geo_time',
                    title: Text('People on site, during a time window'),
                  ),
                ],
              ),
            ),
            const Divider(),
            ListTile(
              leading: const Icon(Icons.place_outlined),
              title: Text(
                _lat == null
                    ? 'No location'
                    : '${_lat!.toStringAsFixed(5)}, ${_lng!.toStringAsFixed(5)}',
              ),
              subtitle: const Text(
                'Used for on-site votes and nearby discovery',
              ),
              trailing: TextButton(
                onPressed: _useMyLocation,
                child: const Text('Use my location'),
              ),
            ),
            if (_lat != null)
              TextFormField(
                controller: _radius,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Radius (meters)'),
              ),
            if (_license == 'geo_time') ...[
              ListTile(
                leading: const Icon(Icons.schedule),
                title: const Text('Voting opens'),
                subtitle: Text(_fmt(_start)),
                onTap: () async {
                  final d = await _pick(_start);
                  if (d != null) setState(() => _start = d);
                },
              ),
              ListTile(
                leading: const Icon(Icons.schedule_outlined),
                title: const Text('Voting closes'),
                subtitle: Text(_fmt(_end)),
                onTap: () async {
                  final d = await _pick(_end);
                  if (d != null) setState(() => _end = d);
                },
              ),
            ],
            const SizedBox(height: 24),
            FilledButton(onPressed: _save, child: const Text('Save')),
          ],
        ),
      ),
    ),
  );
}
