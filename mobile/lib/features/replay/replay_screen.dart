import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import '../../core/theme/app_tokens.dart';
import '../../core/widgets/stockdost_components.dart';
import '../auth/auth_state.dart';

class _ReplayStep {
  final String dateLabel;
  final double hblPrice;
  final String headline;
  final bool major;

  const _ReplayStep({
    required this.dateLabel,
    required this.hblPrice,
    required this.headline,
    this.major = false,
  });
}

const List<_ReplayStep> _kScenarioSteps = [
  _ReplayStep(dateLabel: 'Day 1 • 01 Mar', hblPrice: 150.0, headline: 'PSX opens steady ahead of quarterly earnings.'),
  _ReplayStep(dateLabel: 'Day 2 • 02 Mar', hblPrice: 144.0, headline: 'Global crude dip weighs on banking & energy stocks.'),
  _ReplayStep(dateLabel: 'Day 3 • 03 Mar', hblPrice: 136.5, headline: 'Sharp broad-market selloff triggers 6% KSE-100 drawdown.', major: true),
  _ReplayStep(dateLabel: 'Day 4 • 04 Mar', hblPrice: 141.0, headline: 'Value buyers return as SBP reaffirms macro stability.'),
  _ReplayStep(dateLabel: 'Day 5 • 05 Mar', hblPrice: 149.5, headline: 'Banking sector recovers prior week losses.'),
  _ReplayStep(dateLabel: 'Day 6 • 06 Mar', hblPrice: 156.0, headline: 'KSE-100 closes above pre-drop levels on strong earnings.'),
];

class ReplayScreen extends ConsumerStatefulWidget {
  const ReplayScreen({super.key});

  @override
  ConsumerState<ReplayScreen> createState() => _ReplayScreenState();
}

class _ReplayScreenState extends ConsumerState<ReplayScreen> {
  String? _liveReplayId;
  bool _busy = false;
  int _step = 0;
  double _cash = 50000.0;
  double _equity = 50000.0;
  int _hblQty = 0;
  double _hblPrice = 150.0;

  void _applyLivePayload(Map<String, dynamic> data) {
    final quotes = (data['visible_quotes'] as Map?) ?? {};
    final holdings = (data['holdings'] as Map?) ?? {};
    setState(() {
      _liveReplayId = data['replay_id'] as String?;
      _step = (data['step_index'] as num?)?.toInt() ?? 0;
      _cash = double.tryParse(data['cash'].toString()) ?? 50000.0;
      _equity = double.tryParse(data['equity'].toString()) ?? 50000.0;
      _hblPrice = double.tryParse((quotes['HBL'] ?? '150').toString()) ?? 150.0;
      _hblQty = (holdings['HBL'] as num?)?.toInt() ?? 0;
    });
  }

  Future<void> _ensureLiveStarted() async {
    if (_liveReplayId != null) return;
    final data = await ref.read(apiClientProvider).startReplay();
    _applyLivePayload(data);
  }

  Future<void> _stepForward() async {
    if (_busy) return;
    final auth = ref.read(authProvider);
    if (auth.isLiveApi) {
      setState(() => _busy = true);
      try {
        await _ensureLiveStarted();
        final data = await ref.read(apiClientProvider).stepReplay(_liveReplayId!);
        _applyLivePayload(data);
      } finally {
        if (mounted) setState(() => _busy = false);
      }
      return;
    }

    if (_step + 1 < _kScenarioSteps.length) {
      setState(() {
        _step += 1;
        _hblPrice = _kScenarioSteps[_step].hblPrice;
        _equity = _cash + (_hblQty * _hblPrice);
      });
    }
  }

  Future<void> _reset() async {
    if (_busy) return;
    final auth = ref.read(authProvider);
    if (auth.isLiveApi && _liveReplayId != null) {
      setState(() => _busy = true);
      try {
        final data = await ref.read(apiClientProvider).resetReplay(_liveReplayId!);
        _applyLivePayload(data);
      } finally {
        if (mounted) setState(() => _busy = false);
      }
      return;
    }

    setState(() {
      _step = 0;
      _cash = 50000.0;
      _equity = 50000.0;
      _hblQty = 0;
      _hblPrice = _kScenarioSteps[0].hblPrice;
    });
  }

  Future<void> _trade50(String side) async {
    if (_busy) return;
    final auth = ref.read(authProvider);
    if (auth.isLiveApi) {
      setState(() => _busy = true);
      try {
        await _ensureLiveStarted();
        final data = await ref.read(apiClientProvider).replayTrade(
              replayId: _liveReplayId!,
              side: side,
              symbol: 'HBL',
              quantity: 50,
            );
        _applyLivePayload(data);
      } catch (e) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
        }
      } finally {
        if (mounted) setState(() => _busy = false);
      }
      return;
    }

    final price = _kScenarioSteps[_step].hblPrice;
    if (side == 'BUY') {
      final cost = price * 50;
      if (_cash < cost) return;
      setState(() {
        _cash -= cost;
        _hblQty += 50;
        _equity = _cash + (_hblQty * price);
      });
    } else {
      if (_hblQty < 50) return;
      setState(() {
        _cash += price * 50;
        _hblQty -= 50;
        _equity = _cash + (_hblQty * price);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final safeIdx = _step.clamp(0, _kScenarioSteps.length - 1);
    final current = _kScenarioSteps[safeIdx];
    final pnl = _equity - 50000.0;
    final visibleNews = _kScenarioSteps.sublist(0, safeIdx + 1).reversed.toList();

    return ListView(
      primary: false,
      physics: const AlwaysScrollableScrollPhysics(parent: BouncingScrollPhysics()),
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        Card(
          color: AppColors.mistGreen,
          child: Padding(
            padding: const EdgeInsets.all(AppSpacing.md),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('PSX Crash & Recovery Replay', style: AppTypography.h3),
                    Text(
                      '${current.dateLabel} (Step ${safeIdx + 1}/${_kScenarioSteps.length})',
                      key: const Key('replay_step_label'),
                      style: AppTypography.caption,
                    ),
                  ],
                ),
                const StatusBadge(label: 'Replay', type: StatusBadgeType.inReview),
              ],
            ),
          ),
        ),
        const SizedBox(height: AppSpacing.md),

        Card(
          child: Padding(
            padding: const EdgeInsets.all(AppSpacing.md),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Isolated Replay Equity', style: AppTypography.bodySmall),
                Text('Rs. ${_equity.toStringAsFixed(0)}', style: AppTypography.h1),
                const SizedBox(height: AppSpacing.xs),
                Row(
                  children: [
                    StatusBadge(
                      label: '${pnl >= 0 ? '+' : ''}Rs. ${pnl.toStringAsFixed(0)}',
                      type: pnl >= 0 ? StatusBadgeType.gain : StatusBadgeType.loss,
                    ),
                    const SizedBox(width: AppSpacing.sm),
                    Text(
                      'HBL: Rs. ${_hblPrice.toStringAsFixed(2)} • Held: $_hblQty',
                      style: AppTypography.caption,
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.md),
                Row(
                  children: [
                    Expanded(
                      child: OutlinedButton(
                        key: const Key('replay_buy_btn'),
                        onPressed: _busy ? null : () => _trade50('BUY'),
                        child: const Text('Buy 50 HBL'),
                      ),
                    ),
                    const SizedBox(width: AppSpacing.xs),
                    Expanded(
                      child: OutlinedButton(
                        onPressed: (!_busy && _hblQty >= 50) ? () => _trade50('SELL') : null,
                        child: const Text('Sell 50 HBL'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AppSpacing.xs),
                Row(
                  children: [
                    Expanded(
                      child: FilledButton.icon(
                        key: const Key('replay_step_btn'),
                        onPressed: (!_busy && safeIdx + 1 < _kScenarioSteps.length) ? _stepForward : null,
                        icon: const Icon(Icons.skip_next),
                        label: const Text('Step Next Day'),
                      ),
                    ),
                    const SizedBox(width: AppSpacing.xs),
                    IconButton(
                      onPressed: _busy ? null : _reset,
                      icon: const Icon(Icons.refresh, color: AppColors.teal),
                      tooltip: 'Reset replay',
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: AppSpacing.md),

        Text('Revealed Timeline (No Future Data)', style: AppTypography.h3),
        const SizedBox(height: AppSpacing.xs),
        ...visibleNews.map(
          (item) => Card(
            child: ListTile(
              title: Text(item.headline, style: AppTypography.bodySmall.copyWith(color: AppColors.textPrimary)),
              subtitle: Text('${item.dateLabel} • HBL Rs. ${item.hblPrice.toStringAsFixed(2)}'),
              trailing: item.major
                  ? const StatusBadge(label: 'Major News', type: StatusBadgeType.inReview)
                  : null,
            ),
          ),
        ),
      ],
    );
  }
}
