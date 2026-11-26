import 'package:dio/dio.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/config.dart';
import '../common.dart';

/// The back-end address is configurable for tests (subject V.5).
class ServerScreen extends StatefulWidget {
  const ServerScreen({super.key});

  @override
  State<ServerScreen> createState() => _ServerScreenState();
}

class _ServerScreenState extends State<ServerScreen> {
  late final _url = TextEditingController(
    text: context.read<AppConfig>().apiUrl,
  );
  String? _status;

  Future<void> _test() async {
    setState(() => _status = 'Checking...');
    try {
      final r = await Dio(
        BaseOptions(connectTimeout: const Duration(seconds: 5)),
      ).get('${_url.text.trim()}/api/v1/health');
      setState(() => _status = 'OK: version ${r.data['version']}');
    } catch (_) {
      setState(() => _status = 'Server unreachable');
    }
  }

  Future<void> _save() async {
    await context.read<AppConfig>().setApiUrl(_url.text);
    if (mounted) {
      showMessage(context, 'Server saved');
      Navigator.pop(context);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Server')),
    body: ListView(
      padding: const EdgeInsets.all(24),
      children: [
        TextField(
          controller: _url,
          keyboardType: TextInputType.url,
          decoration: const InputDecoration(
            labelText: 'Back-end address',
            hintText: 'http://192.168.1.10:8000',
            helperText: 'Android emulator: http://10.0.2.2:8000',
          ),
        ),
        const SizedBox(height: 16),
        Row(
          children: [
            OutlinedButton(onPressed: _test, child: const Text('Test')),
            const SizedBox(width: 12),
            FilledButton(onPressed: _save, child: const Text('Save')),
          ],
        ),
        if (_status != null)
          Padding(
            padding: const EdgeInsets.only(top: 16),
            child: Text(_status!),
          ),
      ],
    ),
  );
}
