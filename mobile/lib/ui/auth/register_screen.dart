import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/auth.dart';
import '../common.dart';

String? passwordRule(String? v) {
  if (v == null || v.length < 8) return 'At least 8 characters';
  if (!RegExp(r'[A-Za-z]').hasMatch(v) || !RegExp(r'\d').hasMatch(v)) {
    return 'Use letters and digits';
  }
  return null;
}

class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _email = TextEditingController();
  final _password = TextEditingController();
  String? _done;

  Future<void> _submit() async {
    if (!_form.currentState!.validate()) return;
    final message = await attempt(
      context,
      () => context.read<AuthController>().register(
        _name.text.trim(),
        _email.text.trim(),
        _password.text,
      ),
    );
    if (message != null && mounted) setState(() => _done = message);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Create an account')),
    body: SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: ConstrainedPage(
        maxWidth: 420,
        child: _done != null
            ? Column(
                children: [
                  const Icon(Icons.mark_email_read_outlined, size: 64),
                  const SizedBox(height: 16),
                  Text(_done!, textAlign: TextAlign.center),
                  const SizedBox(height: 8),
                  const Text(
                    'Open the link in the e-mail, then log in.',
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 24),
                  FilledButton(
                    onPressed: () => Navigator.pop(context),
                    child: const Text('Back to log in'),
                  ),
                ],
              )
            : Form(
                key: _form,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    TextFormField(
                      controller: _name,
                      decoration: const InputDecoration(
                        labelText: 'Display name',
                      ),
                      validator: (v) => v != null && v.trim().length >= 2
                          ? null
                          : 'At least 2 characters',
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _email,
                      keyboardType: TextInputType.emailAddress,
                      decoration: const InputDecoration(labelText: 'E-mail'),
                      validator: (v) => v != null && v.contains('@')
                          ? null
                          : 'Invalid e-mail',
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _password,
                      obscureText: true,
                      decoration: const InputDecoration(
                        labelText: 'Password',
                        helperText: '8+ characters with letters and digits',
                      ),
                      validator: passwordRule,
                    ),
                    const SizedBox(height: 24),
                    FilledButton(
                      onPressed: _submit,
                      child: const Text('Create account'),
                    ),
                  ],
                ),
              ),
      ),
    ),
  );
}
