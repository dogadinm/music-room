import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'core/action_log.dart';
import 'core/api.dart';
import 'core/auth.dart';
import 'core/client_info.dart';
import 'core/config.dart';
import 'core/offline.dart';
import 'core/player.dart';
import 'core/realtime.dart';
import 'ui/auth/login_screen.dart';
import 'ui/home_shell.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final prefs = await SharedPreferences.getInstance();
  final config = AppConfig(prefs);
  final client = await ClientInfo.load(prefs);
  final api = ApiClient(config, client, TokenStore());
  final auth = AuthController(api);
  final realtime = Realtime(api);
  final player = PlayerController(api, realtime);
  final logger = ActionLogger(api);
  final offline = OfflineStore(api, prefs);
  await auth.init();

  runApp(
    MultiProvider(
      providers: [
        Provider.value(value: prefs),
        ChangeNotifierProvider.value(value: config),
        Provider.value(value: api),
        ChangeNotifierProvider.value(value: auth),
        Provider.value(value: realtime),
        ChangeNotifierProvider.value(value: player),
        Provider.value(value: logger),
        ChangeNotifierProvider.value(value: offline),
      ],
      child: MusicRoomApp(logger: logger),
    ),
  );
}

class MusicRoomApp extends StatelessWidget {
  const MusicRoomApp({super.key, required this.logger});

  final ActionLogger logger;

  @override
  Widget build(BuildContext context) {
    final status = context.select<AuthController, AuthStatus>((a) => a.status);
    return MaterialApp(
      title: 'Music Room',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF1DB954)),
        useMaterial3: true,
      ),
      darkTheme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF1DB954),
          brightness: Brightness.dark,
        ),
        useMaterial3: true,
      ),
      navigatorObservers: [logger],
      // The mini player stays visible on every screen.
      builder: (context, child) => Column(
        children: [
          Expanded(child: child!),
          if (status == AuthStatus.loggedIn) const MiniPlayer(),
        ],
      ),
      home: switch (status) {
        AuthStatus.unknown => const Scaffold(
          body: Center(child: CircularProgressIndicator()),
        ),
        AuthStatus.loggedOut => const LoginScreen(),
        AuthStatus.loggedIn => const HomeShell(),
      },
    );
  }
}
