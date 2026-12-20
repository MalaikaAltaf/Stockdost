import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/l10n/app_strings.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/stockdost_components.dart';
import '../auth/auth_state.dart';
import '../portfolio/portfolio_state.dart';

final hideBalanceProvider = StateProvider<bool>((ref) => false);

String _formatPkr(double value) {
  final rounded = value.round();
  final str = rounded.abs().toString();
  final buf = StringBuffer();
  for (var i = 0; i < str.length; i++) {
    final posFromRight = str.length - i;
    buf.write(str[i]);
    if (posFromRight > 1 && posFromRight % 3 == 1) {
      buf.write(',');
    }
  }
  return '${rounded < 0 ? '-' : ''}Rs. $buf';
}

class HomeScreen extends ConsumerWidget {
  final ValueChanged<int> onSwitchTab;

  const HomeScreen({super.key, required this.onSwitchTab});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final locale = ref.watch(localeProvider);
    final isUrdu = locale.languageCode == 'ur';
    final s = AppStrings(isUrdu);
    final hideBalance = ref.watch(hideBalanceProvider);
    final portfolio = ref.watch(portfolioProvider);
    final auth = ref.watch(authProvider);

    final retPct = portfolio.returnPct;
    final retGain = retPct >= 0;
    final snapshotStocks = portfolio.instruments.where((i) => i.symbol == 'HBL' || i.symbol == 'OGDC').toList();
    final topTwo = snapshotStocks.isNotEmpty ? snapshotStocks : portfolio.instruments.take(2).toList();

    return RefreshIndicator(
      onRefresh: () => ref.read(portfolioProvider.notifier).refreshFromApi(),
      child: ListView(
        primary: false,
        physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
        padding: const EdgeInsets.fromLTRB(AppSpacing.md, AppSpacing.xs, AppSpacing.md, AppSpacing.xxl),
        children: [
          Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xxs,
            children: [
              StatusBadge(label: s.simulationNotice, type: StatusBadgeType.virtual),
              StatusBadge(
                label: auth.isLiveApi ? 'Live FastAPI' : 'Offline Demo',
                type: auth.isLiveApi ? StatusBadgeType.gain : StatusBadgeType.inReview,
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.md),

          // Greeting Header
          Text(
            isUrdu ? 'صبح بخیر، ${auth.displayName}' : 'Good morning, ${auth.displayName}',
            style: AppTypography.h2,
          ),
          const SizedBox(height: AppSpacing.xxs),
          Text(s.subtitle, style: AppTypography.bodySmall),
          const SizedBox(height: AppSpacing.md),

          // Virtual Portfolio Hero Card (Live from portfolioProvider)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.md),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Row(
                        children: [
                          Text(s.virtualPortfolio, style: AppTypography.bodySmall),
                          const SizedBox(width: 6),
                          const Icon(Icons.info_outline, size: 16, color: AppColors.textMuted),
                        ],
                      ),
                      IconButton(
                        key: const Key('toggle_balance_visibility'),
                        onPressed: () =>
                            ref.read(hideBalanceProvider.notifier).state = !hideBalance,
                        icon: Icon(
                          hideBalance ? Icons.visibility_off_outlined : Icons.visibility_outlined,
                          color: AppColors.textMuted,
                        ),
                        tooltip: 'Toggle balance visibility',
                      ),
                    ],
                  ),
                  Text(
                    hideBalance ? 'Rs. ••••••' : _formatPkr(portfolio.equity),
                    key: const Key('hero_equity_value'),
                    style: AppTypography.h1,
                  ),
                  const SizedBox(height: AppSpacing.xs),
                  Row(
                    children: [
                      StatusBadge(
                        label: '${retGain ? '+' : ''}${retPct.toStringAsFixed(2)}%',
                        type: retGain ? StatusBadgeType.gain : StatusBadgeType.loss,
                      ),
                      const SizedBox(width: AppSpacing.xs),
                      Text(s.sinceStart, style: AppTypography.bodySmall),
                    ],
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  PortfolioSparkline(
                    points: [
                      portfolio.startingCash * 0.995,
                      portfolio.startingCash * 1.002,
                      portfolio.startingCash * 0.999,
                      portfolio.startingCash * 1.011,
                      portfolio.startingCash * 1.018,
                      portfolio.equity,
                    ],
                  ),
                  const Divider(height: AppSpacing.lg, color: AppColors.borderSubtle),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(s.availableCash, style: AppTypography.caption),
                          const SizedBox(height: 2),
                          Text(
                            hideBalance ? 'Rs. •••••' : _formatPkr(portfolio.cash),
                            style: AppTypography.body.copyWith(fontWeight: FontWeight.w600),
                          ),
                        ],
                      ),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          Text(s.investedValue, style: AppTypography.caption),
                          const SizedBox(height: 2),
                          Text(
                            hideBalance ? 'Rs. •••••' : _formatPkr(portfolio.investedValue),
                            style: AppTypography.body.copyWith(fontWeight: FontWeight.w600),
                          ),
                        ],
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: AppSpacing.md),

          // Quick Actions Row
          Row(
            children: [
              QuickActionTile(icon: Icons.search, label: s.explore, onTap: () => onSwitchTab(1)),
              const SizedBox(width: AppSpacing.xs),
              QuickActionTile(icon: Icons.history, label: s.replay, onTap: () => onSwitchTab(3)),
              const SizedBox(width: AppSpacing.xs),
              QuickActionTile(icon: Icons.menu_book_outlined, label: s.journal, onTap: () => onSwitchTab(4)),
            ],
          ),
          const SizedBox(height: AppSpacing.md),

          // Today's Insight Card (Mist Green #E4EBDD)
          Material(
            color: AppColors.mistGreen,
            borderRadius: BorderRadius.circular(AppRadius.lg),
            child: InkWell(
              borderRadius: BorderRadius.circular(AppRadius.lg),
              onTap: () => onSwitchTab(4),
              child: Padding(
                padding: const EdgeInsets.all(AppSpacing.md),
                child: Row(
                  children: [
                    const Icon(Icons.lightbulb_outline, color: AppColors.teal, size: 24),
                    const SizedBox(width: AppSpacing.sm),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            s.todaysInsight,
                            style: AppTypography.body.copyWith(
                              fontWeight: FontWeight.w600,
                              color: AppColors.teal,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(s.insightBody, style: AppTypography.bodySmall),
                        ],
                      ),
                    ),
                    const Icon(Icons.chevron_right, color: AppColors.teal),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: AppSpacing.lg),

          // Market Snapshot Section
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(s.marketSnapshot, style: AppTypography.h3),
              TextButton(
                onPressed: () => onSwitchTab(1),
                child: Text(
                  s.viewAll,
                  style: AppTypography.bodySmall.copyWith(
                    color: AppColors.teal,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.xs),

          ...topTwo.map(
            (inst) => Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xs),
              child: _MarketRowCard(
                symbol: inst.symbol,
                name: inst.name,
                price: 'Rs. ${inst.price.toStringAsFixed(2)}',
                change: '${inst.changePct >= 0 ? '+' : ''}${inst.changePct.toStringAsFixed(2)}%',
                isGain: inst.changePct >= 0,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _MarketRowCard extends StatelessWidget {
  final String symbol;
  final String name;
  final String price;
  final String change;
  final bool isGain;

  const _MarketRowCard({
    required this.symbol,
    required this.name,
    required this.price,
    required this.change,
    required this.isGain,
  });

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md, vertical: AppSpacing.sm),
        child: Row(
          children: [
            CircleAvatar(
              radius: 20,
              backgroundColor: AppColors.mistGreen,
              child: Text(
                symbol.substring(0, 2),
                style: AppTypography.caption.copyWith(
                  color: AppColors.teal,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            const SizedBox(width: AppSpacing.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(symbol, style: AppTypography.body.copyWith(fontWeight: FontWeight.w600)),
                  Text(name, style: AppTypography.caption),
                ],
              ),
            ),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(price, style: AppTypography.body.copyWith(fontWeight: FontWeight.w600)),
                const SizedBox(height: 4),
                StatusBadge(
                  label: change,
                  type: isGain ? StatusBadgeType.gain : StatusBadgeType.loss,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
