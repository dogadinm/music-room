import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../../core/api.dart';
import '../../core/auth.dart';
import '../../core/config.dart';
import '../common.dart';
import 'forgot_password_screen.dart';
import 'register_screen.dart';
import 'server_screen.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _busy = false;
  bool _needsVerification = false;

  Future<void> _login() async {
    if (!_form.currentState!.validate()) return;
    setState(() => _busy = true);
    try {
      await context.read<AuthController>().login(
        _email.text.trim(),
        _password.text,
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _needsVerification = e.code == 'email_not_verified');
      showMessage(context, e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _social(String provider) async {
    setState(() => _busy = true);
    await attempt(
      context,
      () => context.read<AuthController>().loginWith(provider),
    );
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _resend() async {
    final auth = context.read<AuthController>();
    final ok = await attempt(context, () async {
      await auth.resendVerification(_email.text.trim());
      return true;
    });
    if (ok == true && mounted) {
      showMessage(context, 'Confirmation e-mail sent again');
    }
  }

  @override
  Widget build(BuildContext context) {
    final server = context.watch<AppConfig>().apiUrl;
    return Scaffold(
      appBar: AppBar(
        actions: [
          IconButton(
            tooltip: 'Server address',
            icon: const Icon(Icons.dns_outlined),
            onPressed: () =>
                Navigator.push(context, page('server', const ServerScreen())),
          ),
        ],
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedPage(
            maxWidth: 420,
            child: Form(
              key: _form,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Icon(Icons.graphic_eq, size: 64),
                  const SizedBox(height: 8),
                  Text(
                    'Music Room',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.headlineMedium,
                  ),
                  const SizedBox(height: 32),
                  TextFormField(
                    controller: _email,
                    keyboardType: TextInputType.emailAddress,
                    autofillHints: const [AutofillHints.email],
                    decoration: const InputDecoration(labelText: 'E-mail'),
                    validator: (v) => v != null && v.contains('@')
                        ? null
                        : 'Enter your e-mail',
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: _password,
                    obscureText: true,
                    autofillHints: const [AutofillHints.password],
                    decoration: const InputDecoration(labelText: 'Password'),
                    validator: (v) => v != null && v.isNotEmpty
                        ? null
                        : 'Enter your password',
                    onFieldSubmitted: (_) => _login(),
                  ),
                  if (_needsVerification)
                    TextButton(
                      onPressed: _resend,
                      child: const Text('Send the confirmation e-mail again'),
                    ),
                  const SizedBox(height: 20),
                  FilledButton(
                    onPressed: _busy ? null : _login,
                    child: const Text('Log in'),
                  ),
                  TextButton(
                    onPressed: () => Navigator.push(
                      context,
                      page('forgot_password', const ForgotPasswordScreen()),
                    ),
                    child: const Text('Forgot password?'),
                  ),
                  const Divider(height: 32),
                  OutlinedButton.icon(
                    onPressed: _busy ? null : () => _social('google'),
                    icon: const Icon(Icons.g_mobiledata),
                    label: const Text('Continue with Google'),
                  ),
                  if (BuildConfig.facebookEnabled) ...[
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _busy ? null : () => _social('facebook'),
                      icon: const Icon(Icons.facebook),
                      label: const Text('Continue with Facebook'),
                    ),
                  ],
                  const SizedBox(height: 24),
                  TextButton(
                    onPressed: () => Navigator.push(
                      context,
                      page('register', const RegisterScreen()),
                    ),
                    child: const Text('No account yet? Create one'),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Server: $server',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
