"""Research-backed behavioral & market feature extraction.

Base paper references:
- Odean, T. (1998). Are Investors Reluctant to Realize Their Losses?
  The Journal of Finance, 53(5), 1775-1798. (PGR / PLR Disposition Effect)
- Elkind, D., Kaminski, K., Lo, A. W., et al. (2022). When Do Investors Freak Out?
  (Drawdown velocity, volatility spikes, sell concentration)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Sequence

from .schemas import (
    BehavioralFeatureVector,
    PositionSnapshot,
    ReviewReason,
    TradeRecord,
)


@dataclass(frozen=True)
class DispositionMetrics:
    realized_gains: int
    paper_gains: int
    realized_losses: int
    paper_losses: int
    pgr: float
    plr: float
    de_spread: float  # PGR - PLR in [-1, 1]


def compute_disposition_metrics(
    trades: Sequence[TradeRecord],
    open_positions: Sequence[PositionSnapshot],
) -> DispositionMetrics:
    """Compute Odean (1998) Proportion of Gains Realized (PGR) and Losses Realized (PLR).

    PGR = Realized Gains / (Realized Gains + Paper Gains)
    PLR = Realized Losses / (Realized Losses + Paper Losses)
    DE  = PGR - PLR  (> 0 indicates disposition effect: selling winners early, holding losers)
    """
    realized_gains = 0
    realized_losses = 0

    for t in trades:
        if t.side == "SELL" and t.avg_cost_at_trade > 0:
            if t.price > t.avg_cost_at_trade:
                realized_gains += 1
            elif t.price < t.avg_cost_at_trade:
                realized_losses += 1

    paper_gains = 0
    paper_losses = 0
    for p in open_positions:
        if p.quantity > 0 and p.avg_cost > 0:
            if p.current_price > p.avg_cost:
                paper_gains += 1
            elif p.current_price < p.avg_cost:
                paper_losses += 1

    pgr = (
        realized_gains / (realized_gains + paper_gains)
        if (realized_gains + paper_gains) > 0
        else 0.0
    )
    plr = (
        realized_losses / (realized_losses + paper_losses)
        if (realized_losses + paper_losses) > 0
        else 0.0
    )
    de_spread = max(-1.0, min(1.0, pgr - plr))

    return DispositionMetrics(
        realized_gains=realized_gains,
        paper_gains=paper_gains,
        realized_losses=realized_losses,
        paper_losses=paper_losses,
        pgr=round(pgr, 4),
        plr=round(plr, 4),
        de_spread=round(de_spread, 4),
    )


def compute_drawdown_pct(current_equity: float, prior_equity: float) -> float:
    """SRS §7.1 flow-adjusted drawdown percentage D = max(0, -100 * return)."""
    if prior_equity <= 0:
        return 0.0
    ret = (current_equity - prior_equity) / prior_equity
    return round(max(0.0, -100.0 * ret), 4)


def compute_rolling_volatility(equity_series: Sequence[float]) -> float:
    """Compute percentage standard deviation of daily returns over recent equity snapshots."""
    if len(equity_series) < 3:
        return 0.0
    returns: list[float] = []
    for i in range(1, len(equity_series)):
        prev = equity_series[i - 1]
        if prev > 0:
            returns.append(((equity_series[i] - prev) / prev) * 100.0)
    if len(returns) < 2:
        return 0.0
    mean_r = sum(returns) / len(returns)
    var = sum((r - mean_r) ** 2 for r in returns) / (len(returns) - 1)
    return round(math.sqrt(max(0.0, var)), 4)


def extract_behavioral_features(
    *,
    now: datetime,
    current_equity: float,
    equity_1d_ago: float,
    equity_5d_ago: float,
    recent_equity_10d: Sequence[float],
    trades: Sequence[TradeRecord],
    open_positions: Sequence[PositionSnapshot],
    proposed_sell_value: float,
    confirmed_fear_count_30d: int,
    review_skip_rate_30d: float,
    user_reason: ReviewReason,
    risk_tolerance_ordinal: int,
    horizon_years: float,
    news_sentiment_score: float,
) -> BehavioralFeatureVector:
    """Build the 14-feature vector from authoritative portfolio, trade, and news state."""
    dd_1d = compute_drawdown_pct(current_equity, equity_1d_ago)
    dd_5d = compute_drawdown_pct(current_equity, equity_5d_ago)
    vol_10d = compute_rolling_volatility(recent_equity_10d)

    # Drawdown velocity: how sharp is today's drop relative to normal volatility (floor 0.5%)
    dd_velocity = round(dd_1d / max(0.5, vol_10d), 4)

    disp = compute_disposition_metrics(trades, open_positions)

    seven_days_ago = now - timedelta(days=7)
    trades_last_7d = sum(1 for t in trades if t.executed_at >= seven_days_ago)

    sell_concentration = (
        max(0.0, min(1.0, proposed_sell_value / current_equity))
        if current_equity > 0 and proposed_sell_value > 0
        else 0.0
    )

    # Days since last realized loss (capped at 90.0 when no loss history)
    loss_dates = [
        t.executed_at
        for t in trades
        if t.side == "SELL" and t.avg_cost_at_trade > 0 and t.price < t.avg_cost_at_trade
    ]
    if loss_dates:
        latest_loss = max(loss_dates)
        days_since_loss = max(0.0, min(90.0, (now - latest_loss).total_seconds() / 86400.0))
    else:
        days_since_loss = 90.0

    explicit_fear = 1 if user_reason == ReviewReason.MARKET_FEAR else 0
    horizon_mismatch = (
        1 if (horizon_years >= 3.0 and sell_concentration >= 0.35 and dd_1d >= 2.0) else 0
    )

    return BehavioralFeatureVector(
        drawdown_1d_pct=dd_1d,
        drawdown_5d_pct=dd_5d,
        drawdown_velocity=dd_velocity,
        portfolio_volatility_10d=vol_10d,
        pgr_plr_spread=disp.de_spread,
        trades_last_7d=trades_last_7d,
        sell_concentration_ratio=round(sell_concentration, 4),
        confirmed_fear_count_30d=max(0, confirmed_fear_count_30d),
        review_skip_rate_30d=max(0.0, min(1.0, review_skip_rate_30d)),
        days_since_last_loss_realized=round(days_since_loss, 2),
        explicit_fear_intent=explicit_fear,
        risk_tolerance_ordinal=max(1, min(3, risk_tolerance_ordinal)),
        horizon_mismatch_flag=horizon_mismatch,
        news_sentiment_score=max(-1.0, min(1.0, news_sentiment_score)),
    )
