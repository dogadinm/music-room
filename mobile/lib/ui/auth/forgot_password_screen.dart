import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/auth.dart';
import '../common.dart';
import 'register_screen.dart';

/// Step 1: ask for a reset e-mail. Step 2: paste the code from the e-mail and choose a new
/// password (the link in the e-mail also opens a web form doing the same).
class ForgotPasswordScreen extends StatefulWidget {
  const ForgotPasswordScreen({super.key});

  @override
  State<ForgotPasswordScreen> createState() => _ForgotPasswordScreenState();
}

class _ForgotPasswordScreenState extends State<ForgotPasswordScreen> {
  final _email = TextEditingController();
  final _code = TextEditingController();
  final _password = TextEditingController();
  final _form = GlobalKey<FormState>();
  bool _sent = false;

  Future<void> _send() async {
    final auth = context.read<AuthController>();
    final ok = await attempt(context, () async {
      await auth.forgotPassword(_email.text.trim());
      return true;
    });
    if (ok == true && mounted) setState(() => _sent = true);
  }

  Future<void> _reset() async {
    if (!_form.currentState!.validate()) return;
    final auth = context.read<AuthController>();
    final ok = await attempt(context, () async {
      await auth.resetPassword(_code.text.trim(), _password.text);
      return true;
    });
    if (ok == true && mounted) {
      showMessage(context, 'Password changed, you can log in');
      Navigator.pop(context);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Reset password')),
    body: SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: ConstrainedPage(
        maxWidth: 420,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            TextField(
              controller: _email,
              keyboardType: TextInputType.emailAddress,
              decoration: const InputDecoration(labelText: 'E-mail'),
            ),
            const SizedBox(height: 12),
            FilledButton.tonal(
              onPressed: _send,
              child: const Text('Send reset e-mail'),
            ),
            if (_sent) ...[
              const Divider(height: 40),
              const Text(
                'Paste the code from the e-mail (or open its link) and choose a new '
                'password.',
              ),
              const SizedBox(height: 12),
              Form(
                key: _form,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    TextFormField(
                      controller: _code,
                      decoration: const InputDecoration(labelText: 'Code'),
                      validator: (v) => v != null && v.trim().length > 10
                          ? null
                          : 'Paste the code',
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _password,
                      obscureText: true,
                      decoration: const InputDecoration(
                        labelText: 'New password',
                      ),
                      validator: passwordRule,
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: _reset,
                      child: const Text('Change password'),
                    ),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    ),
  );
}
