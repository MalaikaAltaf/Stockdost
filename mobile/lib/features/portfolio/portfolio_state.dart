import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_client.dart';
import '../auth/auth_state.dart';

class PsxInstrument {
  final String id;
  final String symbol;
  final String name;
  final String sector;
  final double price;
  final double changePct;
  final String sourceLabel;

  const PsxInstrument({
    required this.id,
    required this.symbol,
    required this.name,
    required this.sector,
    required this.price,
    required this.changePct,
    this.sourceLabel = 'PSX Fixture v1.0',
  });
}

class HoldingItem {
  final String symbol;
  final String name;
  final int quantity;
  final double avgCost;
  final double currentPrice;
  final double realizedPnl;

  const HoldingItem({
    required this.symbol,
    required this.name,
    required this.quantity,
    required this.avgCost,
    required this.currentPrice,
    this.realizedPnl = 0.0,
  });

  double get marketValue => quantity * currentPrice;
  double get unrealizedPnl => quantity * (currentPrice - avgCost);
}

class TradeHistoryItem {
  final String symbol;
  final String side; // BUY | SELL
  final int quantity;
  final double price;
  final DateTime executedAt;
  final bool selfReported;

  const TradeHistoryItem({
    required this.symbol,
    required this.side,
    required this.quantity,
    required this.price,
    required this.executedAt,
    this.selfReported = false,
  });
}

class PortfolioState {
  final bool loading;
  final List<PsxInstrument> instruments;
  final double startingCash;
  final double cash;
  final Map<String, HoldingItem> paperHoldings;
  final Map<String, HoldingItem> manualHoldings;
  final List<TradeHistoryItem> trades;

  const PortfolioState({
    this.loading = false,
    required this.instruments,
    required this.startingCash,
    required this.cash,
    required this.paperHoldings,
    required this.manualHoldings,
    required this.trades,
  });

  double get investedValue =>
      paperHoldings.values.fold(0.0, (sum, h) => sum + h.marketValue);
  double get equity => cash + investedValue;
  double get unrealizedPnl =>
      paperHoldings.values.fold(0.0, (sum, h) => sum + h.unrealizedPnl);
  double get realizedPnl =>
      paperHoldings.values.fold(0.0, (sum, h) => sum + h.realizedPnl);
  double get returnPct =>
      startingCash > 0 ? ((equity - startingCash) / startingCash) * 100.0 : 0.0;
}

const List<PsxInstrument> kPsxInstruments = [
  PsxInstrument(id: 'local-hbl', symbol: 'HBL', name: 'Habib Bank Ltd.', sector: 'Banks', price: 152.50, changePct: 1.20),
  PsxInstrument(id: 'local-mcb', symbol: 'MCB', name: 'MCB Bank Ltd.', sector: 'Banks', price: 246.40, changePct: 1.82),
  PsxInstrument(id: 'local-ogdc', symbol: 'OGDC', name: 'Oil & Gas Dev. Co.', sector: 'Oil & Gas', price: 210.80, changePct: -0.84),
  PsxInstrument(id: 'local-ppl', symbol: 'PPL', name: 'Pakistan Petroleum Ltd.', sector: 'Oil & Gas', price: 131.20, changePct: -2.45),
  PsxInstrument(id: 'local-hubc', symbol: 'HUBC', name: 'Hub Power Company', sector: 'Energy', price: 121.30, changePct: 2.80),
  PsxInstrument(id: 'local-engro', symbol: 'ENGRO', name: 'Engro Corporation', sector: 'Fertilizer', price: 320.50, changePct: 1.75),
  PsxInstrument(id: 'local-ffc', symbol: 'FFC', name: 'Fauji Fertilizer Co.', sector: 'Fertilizer', price: 191.00, changePct: 1.38),
  PsxInstrument(id: 'local-luck', symbol: 'LUCK', name: 'Lucky Cement Ltd.', sector: 'Cement', price: 878.50, changePct: -1.29),
];

double _toDouble(dynamic v) {
  if (v == null) return 0.0;
  if (v is num) return v.toDouble();
  return double.tryParse(v.toString()) ?? 0.0;
}

class PortfolioNotifier extends StateNotifier<PortfolioState> {
  final Ref _ref;

  PortfolioNotifier(this._ref)
      : super(
          const PortfolioState(
            instruments: kPsxInstruments,
            startingCash: 100000.0,
            cash: 24000.0,
            paperHoldings: {
              'HBL': HoldingItem(
                symbol: 'HBL',
                name: 'Habib Bank Ltd.',
                quantity: 250,
                avgCost: 145.00,
                currentPrice: 152.50,
              ),
              'OGDC': HoldingItem(
                symbol: 'OGDC',
                name: 'Oil & Gas Dev. Co.',
                quantity: 200,
                avgCost: 199.00,
                currentPrice: 210.80,
              ),
            },
            manualHoldings: {},
            trades: [],
          ),
        );

  /// Fetch authoritative instruments, holdings, cash, and trades from FastAPI.
  Future<void> refreshFromApi() async {
    final auth = _ref.read(authProvider);
    if (!auth.isLiveApi || auth.paperPortfolioId == null) return;

    final api = _ref.read(apiClientProvider);
    state = PortfolioState(
      loading: true,
      instruments: state.instruments,
      startingCash: state.startingCash,
      cash: state.cash,
      paperHoldings: state.paperHoldings,
      manualHoldings: state.manualHoldings,
      trades: state.trades,
    );

    try {
      final rawInsts = await api.listInstruments();
      final insts = rawInsts
          .map(
            (m) => PsxInstrument(
              id: m['id'] as String,
              symbol: m['symbol'] as String,
              name: m['name'] as String,
              sector: m['sector'] as String,
              price: _toDouble(m['latest_price']),
              changePct: _toDouble(m['change_pct']),
              sourceLabel: (m['source'] as String?) ?? 'PSX Fixture',
            ),
          )
          .toList();

      final summary = await api.getPortfolio(auth.paperPortfolioId!);
      final rawTrades = await api.listTrades(auth.paperPortfolioId!);

      final holdings = <String, HoldingItem>{};
      for (final raw in (summary['holdings'] as List? ?? [])) {
        final h = raw as Map<String, dynamic>;
        final sym = h['symbol'] as String;
        holdings[sym] = HoldingItem(
          symbol: sym,
          name: h['name'] as String,
          quantity: (h['quantity'] as num).toInt(),
          avgCost: _toDouble(h['avg_cost']),
          currentPrice: _toDouble(h['latest_price']),
          realizedPnl: _toDouble(h['realized_pnl']),
        );
      }

      final trades = rawTrades
          .map(
            (t) => TradeHistoryItem(
              symbol: t['symbol'] as String,
              side: t['side'] as String,
              quantity: (t['quantity'] as num).toInt(),
              price: _toDouble(t['executed_price']),
              executedAt: DateTime.tryParse(t['executed_at'].toString()) ?? DateTime.now(),
              selfReported: (t['self_reported'] as bool?) ?? false,
            ),
          )
          .toList();

      state = PortfolioState(
        loading: false,
        instruments: insts.isEmpty ? kPsxInstruments : insts,
        startingCash: _toDouble(summary['starting_cash']),
        cash: _toDouble(summary['cash']),
        paperHoldings: holdings,
        manualHoldings: state.manualHoldings,
        trades: trades,
      );
    } catch (_) {
      state = PortfolioState(
        loading: false,
        instruments: state.instruments,
        startingCash: state.startingCash,
        cash: state.cash,
        paperHoldings: state.paperHoldings,
        manualHoldings: state.manualHoldings,
        trades: state.trades,
      );
    }
  }

  /// Execute a simulated paper BUY or SELL order (live FastAPI when authenticated, local fallback in demo).
  Future<String?> submitPaperTrade({
    required PsxInstrument instrument,
    required String side,
    required int quantity,
  }) async {
    if (quantity <= 0) return 'Quantity must be positive.';

    final auth = _ref.read(authProvider);
    if (auth.isLiveApi && auth.paperPortfolioId != null) {
      try {
        await _ref.read(apiClientProvider).submitTrade(
              portfolioId: auth.paperPortfolioId!,
              instrumentId: instrument.id,
              side: side,
              quantity: quantity,
            );
        await refreshFromApi();
        return null;
      } catch (e) {
        return e.toString();
      }
    }

    // Offline demo mode fallback
    final total = quantity * instrument.price;
    final holdings = Map<String, HoldingItem>.from(state.paperHoldings);
    final existing = holdings[instrument.symbol];

    if (side == 'BUY') {
      if (state.cash < total) return 'Insufficient virtual cash balance.';
      final newQty = (existing?.quantity ?? 0) + quantity;
      final newAvg = existing == null
          ? instrument.price
          : ((existing.quantity * existing.avgCost) + total) / newQty;
      holdings[instrument.symbol] = HoldingItem(
        symbol: instrument.symbol,
        name: instrument.name,
        quantity: newQty,
        avgCost: newAvg,
        currentPrice: instrument.price,
        realizedPnl: existing?.realizedPnl ?? 0.0,
      );
      state = PortfolioState(
        instruments: state.instruments,
        startingCash: state.startingCash,
        cash: state.cash - total,
        paperHoldings: holdings,
        manualHoldings: state.manualHoldings,
        trades: [
          TradeHistoryItem(
            symbol: instrument.symbol,
            side: 'BUY',
            quantity: quantity,
            price: instrument.price,
            executedAt: DateTime.now(),
          ),
          ...state.trades,
        ],
      );
      return null;
    } else {
      if (existing == null || existing.quantity < quantity) {
        return 'Insufficient shares held to sell.';
      }
      final realizedDelta = (instrument.price - existing.avgCost) * quantity;
      final remainingQty = existing.quantity - quantity;
      if (remainingQty == 0) {
        holdings.remove(instrument.symbol);
      } else {
        holdings[instrument.symbol] = HoldingItem(
          symbol: existing.symbol,
          name: existing.name,
          quantity: remainingQty,
          avgCost: existing.avgCost,
          currentPrice: instrument.price,
          realizedPnl: existing.realizedPnl + realizedDelta,
        );
      }
      state = PortfolioState(
        instruments: state.instruments,
        startingCash: state.startingCash,
        cash: state.cash + total,
        paperHoldings: holdings,
        manualHoldings: state.manualHoldings,
        trades: [
          TradeHistoryItem(
            symbol: instrument.symbol,
            side: 'SELL',
            quantity: quantity,
            price: instrument.price,
            executedAt: DateTime.now(),
          ),
          ...state.trades,
        ],
      );
      return null;
    }
  }
}

final portfolioProvider = StateNotifierProvider<PortfolioNotifier, PortfolioState>(
  (ref) => PortfolioNotifier(ref),
);
