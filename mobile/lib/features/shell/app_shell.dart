import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/l10n/app_strings.dart';
import '../../core/network/api_client.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/stockdost_components.dart';
import '../auth/auth_state.dart';
import '../coach/coach_screen.dart';
import '../home/home_screen.dart';
import '../market/market_screen.dart';
import '../portfolio/portfolio_screen.dart';
import '../replay/replay_screen.dart';

final activeTabProvider = StateProvider<int>((ref) => 0);

class AppShell extends ConsumerWidget {
  const AppShell({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final activeTab = ref.watch(activeTabProvider);
    final locale = ref.watch(localeProvider);
    final isUrdu = locale.languageCode == 'ur';
    final s = AppStrings(isUrdu);

    final pages = [
      HomeScreen(onSwitchTab: (idx) => ref.read(activeTabProvider.notifier).state = idx),
      const MarketScreen(),
      const PortfolioScreen(),
      const ReplayScreen(),
      const CoachScreen(),
    ];

    return Directionality(
      textDirection: isUrdu ? TextDirection.rtl : TextDirection.ltr,
      child: Scaffold(
        appBar: AppBar(
          title: Row(
            children: [
              const StockDostLogoMark(size: 22),
              const SizedBox(width: AppSpacing.xs),
              Text(
                s.appName,
                style: AppTypography.h3.copyWith(
                  color: AppColors.teal,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
          actions: [
            // Language Toggle (EN <-> UR RTL, SRS §11.2)
            TextButton(
              key: const Key('toggle_locale_button'),
              onPressed: () {
                final next = isUrdu ? const Locale('en') : const Locale('ur');
                ref.read(localeProvider.notifier).state = next;
                if (ref.read(authProvider).isLiveApi) {
                  ref.read(apiClientProvider).updateProfile({'locale': next.languageCode});
                }
              },
              child: Text(
                isUrdu ? 'EN' : 'اردو',
                style: AppTypography.bodySmall.copyWith(
                  color: AppColors.teal,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            IconButton(
              onPressed: () {},
              icon: const Icon(Icons.notifications_none_outlined),
              tooltip: 'Notifications',
            ),
            IconButton(
              key: const Key('logout_button'),
              onPressed: () => ref.read(authProvider.notifier).signOut(),
              icon: const Icon(Icons.logout_outlined),
              tooltip: 'Sign out',
            ),
          ],
        ),
        body: IndexedStack(index: activeTab, children: pages),
        bottomNavigationBar: NavigationBar(
          selectedIndex: activeTab,
          onDestinationSelected: (idx) => ref.read(activeTabProvider.notifier).state = idx,
          destinations: [
            NavigationDestination(icon: const Icon(Icons.home_outlined), selectedIcon: const Icon(Icons.home, color: AppColors.teal), label: s.navHome),
            NavigationDestination(icon: const Icon(Icons.bar_chart_outlined), selectedIcon: const Icon(Icons.bar_chart, color: AppColors.teal), label: s.navMarket),
            NavigationDestination(icon: const Icon(Icons.account_balance_wallet_outlined), selectedIcon: const Icon(Icons.account_balance_wallet, color: AppColors.teal), label: s.navPortfolio),
            NavigationDestination(icon: const Icon(Icons.history), selectedIcon: const Icon(Icons.history, color: AppColors.teal), label: s.navReplay),
            NavigationDestination(icon: const Icon(Icons.auto_awesome_outlined), selectedIcon: const Icon(Icons.auto_awesome, color: AppColors.teal), label: s.navCoach),
          ],
        ),
      ),
    );
  }
}

class _MilestonePlaceholderTab extends StatelessWidget {
  final String title;
  final String subtitle;

  const _MilestonePlaceholderTab({required this.title, required this.subtitle});

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: Card(
          child: Padding(
            padding: const EdgeInsets.all(AppSpacing.lg),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.layers_outlined, size: 36, color: AppColors.teal),
                const SizedBox(height: AppSpacing.sm),
                Text(title, style: AppTypography.h3),
                const SizedBox(height: AppSpacing.xs),
                Text(subtitle, style: AppTypography.bodySmall, textAlign: TextAlign.center),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
