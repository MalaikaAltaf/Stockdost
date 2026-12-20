import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'core/l10n/app_strings.dart';
import 'core/theme/app_theme.dart';
import 'features/auth/auth_screen.dart';
import 'features/auth/auth_state.dart';
import 'features/shell/app_shell.dart';
import 'features/splash/splash_screen.dart';

void main() {
  runApp(const ProviderScope(child: StockDostApp(showSplash: true)));
}

class _StockDostScrollBehavior extends MaterialScrollBehavior {
  @override
  Set<PointerDeviceKind> get dragDevices => {
        PointerDeviceKind.touch,
        PointerDeviceKind.mouse,
        PointerDeviceKind.trackpad,
        PointerDeviceKind.stylus,
      };
}

class StockDostApp extends ConsumerStatefulWidget {
  final bool showSplash;
  const StockDostApp({super.key, this.showSplash = false});

  @override
  ConsumerState<StockDostApp> createState() => _StockDostAppState();
}

class _StockDostAppState extends ConsumerState<StockDostApp> {
  late bool _showingSplash;

  @override
  void initState() {
    super.initState();
    _showingSplash = widget.showSplash;
  }

  @override
  Widget build(BuildContext context) {
    final locale = ref.watch(localeProvider);
    final auth = ref.watch(authProvider);

    return MaterialApp(
      title: 'StockDost',
      debugShowCheckedModeBanner: false,
      theme: buildStockDostTheme(),
      scrollBehavior: _StockDostScrollBehavior(),
      locale: locale,
      supportedLocales: const [Locale('en'), Locale('ur')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: _showingSplash
          ? StockDostSplashScreen(
              onFinished: () {
                if (mounted) setState(() => _showingSplash = false);
              },
            )
          : (auth.isAuthenticated ? const AppShell() : const AuthScreen()),
    );
  }
}
