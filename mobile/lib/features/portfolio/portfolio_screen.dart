import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/theme/app_tokens.dart';
import '../../core/widgets/stockdost_components.dart';
import 'portfolio_state.dart';

class PortfolioScreen extends ConsumerStatefulWidget {
  const PortfolioScreen({super.key});

  @override
  ConsumerState<PortfolioScreen> createState() => _PortfolioScreenState();
}

class _PortfolioScreenState extends ConsumerState<PortfolioScreen> {
  String _mode = 'paper'; // paper | manual

  @override
  Widget build(BuildContext context) {
    final portfolio = ref.watch(portfolioProvider);
    final holdings = _mode == 'paper'
        ? portfolio.paperHoldings.values.toList()
        : portfolio.manualHoldings.values.toList();

    return ListView(
      key: const Key('portfolio_list_view'),
      primary: false,
      physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'paper', label: Text('Paper Portfolio')),
            ButtonSegment(value: 'manual', label: Text('Manual Tracking')),
          ],
          selected: {_mode},
          onSelectionChanged: (v) => setState(() => _mode = v.first),
        ),
        const SizedBox(height: AppSpacing.md),

        if (_mode == 'paper') ...[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.md),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('Total Paper Equity', style: AppTypography.bodySmall),
                      const StatusBadge(label: 'Virtual', type: StatusBadgeType.virtual),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text('Rs. ${portfolio.equity.toStringAsFixed(2)}', style: AppTypography.h1),
                  const SizedBox(height: AppSpacing.sm),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      _StatCol(label: 'Cash', value: 'Rs. ${portfolio.cash.toStringAsFixed(0)}'),
                      _StatCol(
                        label: 'Unrealized P&L',
                        value: 'Rs. ${portfolio.unrealizedPnl.toStringAsFixed(0)}',
                        highlightColor: portfolio.unrealizedPnl >= 0 ? AppColors.success : AppColors.error,
                      ),
                      _StatCol(
                        label: 'Realized P&L',
                        value: 'Rs. ${portfolio.realizedPnl.toStringAsFixed(0)}',
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ] else ...[
          Card(
            color: AppColors.mistGreen,
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.md),
              child: Text(
                'Manual Tracking Mode: Self-reported external holdings are strictly isolated from your virtual paper cash balance (SRS FR-09).',
                style: AppTypography.bodySmall.copyWith(color: AppColors.textPrimary),
              ),
            ),
          ),
        ],
        const SizedBox(height: AppSpacing.lg),

        Text('Holdings (${holdings.length})', style: AppTypography.h3),
        const SizedBox(height: AppSpacing.xs),
        if (holdings.isEmpty)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Text(
                'No holdings recorded in this portfolio yet.',
                style: AppTypography.bodySmall,
                textAlign: TextAlign.center,
              ),
            ),
          )
        else
          ...holdings.map((h) {
            final alloc = portfolio.equity > 0 ? (h.marketValue / portfolio.equity) : 0.0;
            final isGain = h.unrealizedPnl >= 0;
            return Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xs),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(AppSpacing.md),
                  child: Column(
                    children: [
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('${h.symbol} • ${h.quantity} shares',
                                  style: AppTypography.body.copyWith(fontWeight: FontWeight.w600)),
                              Text('Avg Rs. ${h.avgCost.toStringAsFixed(2)}', style: AppTypography.caption),
                            ],
                          ),
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.end,
                            children: [
                              Text('Rs. ${h.marketValue.toStringAsFixed(2)}',
                                  style: AppTypography.body.copyWith(fontWeight: FontWeight.w600)),
                              StatusBadge(
                                label: '${isGain ? '+' : ''}Rs. ${h.unrealizedPnl.toStringAsFixed(0)}',
                                type: isGain ? StatusBadgeType.gain : StatusBadgeType.loss,
                              ),
                            ],
                          ),
                        ],
                      ),
                      const SizedBox(height: AppSpacing.xs),
                      LinearProgressIndicator(
                        value: alloc.clamp(0.0, 1.0),
                        backgroundColor: AppColors.mistGreen,
                        color: AppColors.teal,
                        minHeight: 6,
                        borderRadius: BorderRadius.circular(AppRadius.xs),
                      ),
                    ],
                  ),
                ),
              ),
            );
          }),

        if (portfolio.trades.isNotEmpty) ...[
          const SizedBox(height: AppSpacing.lg),
          Text('Recent Simulated Trades', style: AppTypography.h3),
          const SizedBox(height: AppSpacing.xs),
          ...portfolio.trades.take(10).map(
                (t) => Card(
                  child: ListTile(
                    title: Text('${t.side} ${t.quantity} ${t.symbol}'),
                    subtitle: Text('@ Rs. ${t.price.toStringAsFixed(2)}'),
                    trailing: StatusBadge(
                      label: t.side,
                      type: t.side == 'BUY' ? StatusBadgeType.gain : StatusBadgeType.loss,
                    ),
                  ),
                ),
              ),
        ],
      ],
    );
  }
}

class _StatCol extends StatelessWidget {
  final String label;
  final String value;
  final Color? highlightColor;

  const _StatCol({required this.label, required this.value, this.highlightColor});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: AppTypography.caption),
        const SizedBox(height: 2),
        Text(
          value,
          style: AppTypography.bodySmall.copyWith(
            color: highlightColor ?? AppColors.textPrimary,
            fontWeight: FontWeight.w600,
          ),
        ),
      ],
    );
  }
}
