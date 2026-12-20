import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/theme/app_tokens.dart';
import '../../core/widgets/stockdost_components.dart';
import '../portfolio/portfolio_state.dart';

const List<String> kPsxSectors = [
  'All',
  'Banks',
  'Energy',
  'Fertilizer',
  'Oil & Gas',
  'Cement',
];

class MarketScreen extends ConsumerStatefulWidget {
  const MarketScreen({super.key});

  @override
  ConsumerState<MarketScreen> createState() => _MarketScreenState();
}

class _MarketScreenState extends ConsumerState<MarketScreen> {
  String _selectedSector = 'All';
  String _searchQuery = '';

  void _openTradeTicket(PsxInstrument inst) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.ivory,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(AppRadius.xl)),
      ),
      builder: (_) => _TradeTicketSheet(instrument: inst),
    );
  }

  @override
  Widget build(BuildContext context) {
    final instruments = ref.watch(portfolioProvider).instruments;
    final filtered = instruments.where((inst) {
      final matchesSector = _selectedSector == 'All' || inst.sector == _selectedSector;
      final q = _searchQuery.trim().toLowerCase();
      final matchesQuery = q.isEmpty ||
          inst.symbol.toLowerCase().contains(q) ||
          inst.name.toLowerCase().contains(q);
      return matchesSector && matchesQuery;
    }).toList();

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(AppSpacing.md, AppSpacing.xs, AppSpacing.md, AppSpacing.xs),
          child: TextField(
            key: const Key('market_search_field'),
            decoration: const InputDecoration(
              hintText: 'Search stocks...',
              prefixIcon: Icon(Icons.search, color: AppColors.textMuted),
            ),
            onChanged: (v) => setState(() => _searchQuery = v),
          ),
        ),
        SizedBox(
          height: 44,
          child: ListView.separated(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
            itemCount: kPsxSectors.length,
            separatorBuilder: (_, __) => const SizedBox(width: AppSpacing.xs),
            itemBuilder: (_, idx) {
              final sector = kPsxSectors[idx];
              final selected = sector == _selectedSector;
              return ChoiceChip(
                key: Key('sector_chip_$sector'),
                label: Text(sector),
                selected: selected,
                selectedColor: AppColors.teal,
                backgroundColor: AppColors.cardSurface,
                labelStyle: AppTypography.caption.copyWith(
                  color: selected ? Colors.white : AppColors.textPrimary,
                  fontWeight: FontWeight.w600,
                ),
                onSelected: (_) => setState(() => _selectedSector = sector),
              );
            },
          ),
        ),
        const SizedBox(height: AppSpacing.xs),
        Expanded(
          child: ListView.separated(
            primary: false,
            physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
            padding: const EdgeInsets.all(AppSpacing.md),
            itemCount: filtered.length,
            separatorBuilder: (_, __) => const SizedBox(height: AppSpacing.xs),
            itemBuilder: (_, idx) {
              final inst = filtered[idx];
              final isGain = inst.changePct >= 0;
              return Card(
                child: InkWell(
                  key: Key('instrument_tile_${inst.symbol}'),
                  borderRadius: BorderRadius.circular(AppRadius.lg),
                  onTap: () => _openTradeTicket(inst),
                  child: Padding(
                    padding: const EdgeInsets.all(AppSpacing.md),
                    child: Row(
                      children: [
                        CircleAvatar(
                          backgroundColor: AppColors.mistGreen,
                          child: Text(
                            inst.symbol.substring(0, 2),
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
                              Text(inst.symbol, style: AppTypography.body.copyWith(fontWeight: FontWeight.w600)),
                              Text('${inst.name} • ${inst.sector}', style: AppTypography.caption),
                            ],
                          ),
                        ),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          children: [
                            Text(
                              'Rs. ${inst.price.toStringAsFixed(2)}',
                              style: AppTypography.body.copyWith(fontWeight: FontWeight.w600),
                            ),
                            const SizedBox(height: 4),
                            StatusBadge(
                              label: '${isGain ? '+' : ''}${inst.changePct.toStringAsFixed(2)}%',
                              type: isGain ? StatusBadgeType.gain : StatusBadgeType.loss,
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
              );
            },
          ),
        ),
      ],
    );
  }
}

class _TradeTicketSheet extends ConsumerStatefulWidget {
  final PsxInstrument instrument;
  const _TradeTicketSheet({required this.instrument});

  @override
  ConsumerState<_TradeTicketSheet> createState() => _TradeTicketSheetState();
}

class _TradeTicketSheetState extends ConsumerState<_TradeTicketSheet> {
  String _side = 'BUY';
  int _quantity = 10;
  bool _submitting = false;
  String? _error;

  Future<void> _confirmTrade() async {
    if (_submitting) return;
    setState(() {
      _submitting = true;
      _error = null;
    });
    final err = await ref.read(portfolioProvider.notifier).submitPaperTrade(
          instrument: widget.instrument,
          side: _side,
          quantity: _quantity,
        );
    if (!mounted) return;
    if (err != null) {
      setState(() {
        _error = err;
        _submitting = false;
      });
      return;
    }
    Navigator.of(context).pop();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          'Simulated $_side $_quantity ${widget.instrument.symbol} @ Rs. ${widget.instrument.price.toStringAsFixed(2)}',
        ),
        backgroundColor: AppColors.teal,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final portfolio = ref.watch(portfolioProvider);
    final estTotal = _quantity * widget.instrument.price;

    return Padding(
      padding: EdgeInsets.fromLTRB(
        AppSpacing.md,
        AppSpacing.md,
        AppSpacing.md,
        MediaQuery.of(context).viewInsets.bottom + AppSpacing.lg,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('${widget.instrument.symbol} — Trade Ticket', style: AppTypography.h3),
                  Text(widget.instrument.sourceLabel, style: AppTypography.caption),
                ],
              ),
              const StatusBadge(label: 'Virtual', type: StatusBadgeType.virtual),
            ],
          ),
          const SizedBox(height: AppSpacing.md),
          SegmentedButton<String>(
            segments: const [
              ButtonSegment(value: 'BUY', label: Text('Buy')),
              ButtonSegment(value: 'SELL', label: Text('Sell')),
            ],
            selected: {_side},
            onSelectionChanged: (s) => setState(() => _side = s.first),
          ),
          const SizedBox(height: AppSpacing.md),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('Whole Shares', style: AppTypography.body),
              Row(
                children: [
                  IconButton(
                    onPressed: _quantity > 1 ? () => setState(() => _quantity -= 1) : null,
                    icon: const Icon(Icons.remove_circle_outline),
                  ),
                  Text('$_quantity', style: AppTypography.h3),
                  IconButton(
                    onPressed: () => setState(() => _quantity += 10),
                    icon: const Icon(Icons.add_circle_outline, color: AppColors.teal),
                  ),
                ],
              ),
            ],
          ),
          const Divider(color: AppColors.borderSubtle),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('Estimated Total', style: AppTypography.bodySmall),
              Text('Rs. ${estTotal.toStringAsFixed(2)}', style: AppTypography.h3),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            'Available Paper Cash: Rs. ${portfolio.cash.toStringAsFixed(2)}',
            style: AppTypography.caption,
          ),
          if (_error != null) ...[
            const SizedBox(height: AppSpacing.xs),
            Text(_error!, style: AppTypography.bodySmall.copyWith(color: AppColors.error)),
          ],
          const SizedBox(height: AppSpacing.md),
          SizedBox(
            width: double.infinity,
            child: FilledButton(
              key: const Key('confirm_paper_trade_btn'),
              onPressed: _submitting ? null : _confirmTrade,
              child: Text('Confirm Simulated $_side'),
            ),
          ),
        ],
      ),
    );
  }
}
