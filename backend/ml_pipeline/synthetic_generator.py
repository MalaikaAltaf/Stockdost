"""Literature-calibrated behavioral finance dataset generator for StockDost ml_v1.

Grounds synthetic investor profiles and non-linear panic-risk interactions in:
- Lippi, Calegari, & Rossi (2026), IJBM (SCF risk-tolerance distribution priors)
- Odean (1998), Journal of Finance (PGR/PLR disposition effect ratios)
- Elkind, Kaminski, Lo et al. (2022) (non-linear drawdown velocity x volatility x turnover)
- Huang, Wang, & Yang (2023), CAR (FinBERT financial news sentiment polarity)

NOTE: This generates ml_v1 bootstrap data transparently. Real-world predictive
accuracy is NOT claimed until ml_v2 is retrained on user-confirmed FR-22 journals.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

FEATURE_COLUMNS = [
    "drawdown_1d_pct",
    "drawdown_5d_pct",
    "drawdown_velocity",
    "portfolio_volatility_10d",
    "pgr_plr_spread",
    "trades_last_7d",
    "sell_concentration_ratio",
    "confirmed_fear_count_30d",
    "review_skip_rate_30d",
    "days_since_last_loss_realized",
    "explicit_fear_intent",
    "risk_tolerance_ordinal",
    "horizon_mismatch_flag",
    "news_sentiment_score",
]


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -20.0, 20.0)))


def generate_calibrated_behavioral_dataset(
    n_samples: int = 12_000,
    seed: int = 42,
    save_path: Path | None = None,
) -> pd.DataFrame:
    """Generate a temporally ordered behavioral trading dataset across 3 PSX market regimes."""
    rng = np.random.default_rng(seed)

    # Timestamps spanning 365 days for rolling-window temporal validation (no look-ahead)
    start_ts = datetime(2025, 1, 1, tzinfo=timezone.utc)
    day_offsets = np.sort(rng.uniform(0.0, 365.0, size=n_samples))
    timestamps = [start_ts + timedelta(days=float(d)) for d in day_offsets]

    # 3 market regimes mirroring PSX KSE-100 cycles: 0=Calm (60%), 1=Correction (28%), 2=Shock/Crash (12%)
    regime = rng.choice([0, 1, 2], size=n_samples, p=[0.60, 0.28, 0.12])

    # SCF-calibrated risk tolerance distribution (Lippi et al., 2026): ~45% Low, ~38% Med, ~17% High
    risk_tolerance = rng.choice([1, 2, 3], size=n_samples, p=[0.45, 0.38, 0.17])

    # Investor archetypes: 0=Calm Long-Term (45%), 1=Disposition-Prone (25%), 2=Overtrader (15%), 3=Panic-Prone (15%)
    archetype = rng.choice([0, 1, 2, 3], size=n_samples, p=[0.45, 0.25, 0.15, 0.15])

    # Market features conditioned on regime
    vol_10d = np.where(
        regime == 0,
        rng.uniform(0.6, 1.8, n_samples),
        np.where(regime == 1, rng.uniform(1.5, 3.2, n_samples), rng.uniform(2.8, 6.5, n_samples)),
    )
    dd_1d = np.where(
        regime == 0,
        np.clip(rng.exponential(0.6, n_samples), 0.0, 3.5),
        np.where(
            regime == 1,
            np.clip(rng.normal(2.6, 1.1, n_samples), 0.2, 7.5),
            np.clip(rng.normal(5.8, 1.8, n_samples), 1.5, 14.0),
        ),
    )
    dd_5d = np.clip(dd_1d * rng.uniform(1.1, 2.4, n_samples), dd_1d, 28.0)
    dd_velocity = dd_1d / np.maximum(0.5, vol_10d)

    # Financial news sentiment (FinBERT scale -1 to +1) conditioned on regime
    news_sentiment = np.where(
        regime == 0,
        np.clip(rng.normal(0.20, 0.30, n_samples), -1.0, 1.0),
        np.where(
            regime == 1,
            np.clip(rng.normal(-0.35, 0.28, n_samples), -1.0, 1.0),
            np.clip(rng.normal(-0.72, 0.22, n_samples), -1.0, 1.0),
        ),
    )

    # Odean (1998) PGR - PLR spread conditioned on archetype
    pgr_plr_spread = np.where(
        archetype == 1,
        np.clip(rng.normal(0.42, 0.20, n_samples), -0.5, 1.0),
        np.where(
            archetype == 3,
            np.clip(rng.normal(-0.25, 0.25, n_samples), -1.0, 0.5),
            np.clip(rng.normal(0.05, 0.22, n_samples), -0.8, 0.8),
        ),
    )

    trades_last_7d = np.where(
        archetype == 2,
        rng.poisson(7.5, n_samples),
        np.where(archetype == 3, rng.poisson(3.2, n_samples), rng.poisson(1.2, n_samples)),
    )

    # Sell concentration rises sharply for panic-prone investors during corrections/shocks
    base_sell = np.where(
        archetype == 3,
        rng.beta(2.5, 2.2, n_samples),
        np.where(archetype == 2, rng.beta(1.8, 3.2, n_samples), rng.beta(1.1, 5.0, n_samples)),
    )
    sell_concentration = np.clip(base_sell + 0.14 * (regime == 2) + 0.05 * (regime == 1), 0.0, 1.0)

    confirmed_fear_30d = np.where(
        archetype == 3,
        rng.poisson(2.1, n_samples),
        np.where(archetype == 1, rng.poisson(0.7, n_samples), rng.poisson(0.25, n_samples)),
    )
    confirmed_fear_30d = np.clip(confirmed_fear_30d, 0, 8)

    review_skip_rate = np.where(
        archetype == 2,
        rng.beta(3.0, 2.0, n_samples),
        rng.beta(1.3, 3.5, n_samples),
    )

    days_since_loss = np.where(
        (archetype == 3) | (regime >= 1),
        np.clip(rng.exponential(14.0, n_samples), 0.0, 90.0),
        np.clip(rng.exponential(42.0, n_samples), 0.0, 90.0),
    )

    # Explicit fear intent probability rises with drawdown + negative sentiment + panic archetype
    fear_logit = (
        -3.1
        + 0.35 * dd_1d
        + 0.45 * (dd_velocity > 1.6).astype(float)
        + 0.70 * (archetype == 3).astype(float)
        - 0.90 * news_sentiment
        + 0.30 * (risk_tolerance == 1).astype(float)
    )
    explicit_fear_intent = (rng.uniform(0.0, 1.0, n_samples) < _sigmoid(fear_logit)).astype(int)

    # Long-term horizon mismatch flag
    long_horizon = rng.uniform(0.0, 1.0, n_samples) < 0.62
    horizon_mismatch = (long_horizon & (sell_concentration >= 0.35) & (dd_1d >= 2.0)).astype(int)

    # Non-linear latent panic-risk generating function (captures threshold & interaction effects
    # that linear rules miss: velocity x sell_concentration, fear x drawdown, negative news x low risk tol)
    velocity_shock = np.maximum(0.0, dd_velocity - 1.1) ** 1.35
    loss_recency_pressure = np.exp(-days_since_loss / 12.0)

    latent_logit = (
        -3.45
        + 0.28 * dd_1d
        + 0.08 * dd_5d
        + 0.95 * velocity_shock
        + 1.65 * (velocity_shock * sell_concentration)  # Non-linear interaction!
        + 1.35 * explicit_fear_intent
        + 0.55 * (explicit_fear_intent * (dd_1d >= 3.0).astype(float))
        + 0.42 * np.minimum(confirmed_fear_30d, 4)
        + 1.25 * sell_concentration
        + 0.65 * horizon_mismatch
        + 0.60 * loss_recency_pressure
        + 0.14 * np.maximum(0, trades_last_7d - 3)
        + 0.55 * np.maximum(0.0, -pgr_plr_spread)  # Heavy loss-dumping spikes risk
        + 0.40 * np.maximum(0.0, pgr_plr_spread - 0.35)  # Strong disposition bias
        - 0.85 * news_sentiment * (risk_tolerance == 1).astype(float)
        - 0.45 * news_sentiment
        + 0.35 * review_skip_rate
        - 0.30 * (risk_tolerance - 1)
        + rng.normal(0.0, 0.55, n_samples)  # Realistic behavioral noise
    )

    true_prob = _sigmoid(latent_logit)
    y_emotional_risk = (rng.uniform(0.0, 1.0, n_samples) < true_prob).astype(int)

    df = pd.DataFrame(
        {
            "event_timestamp": timestamps,
            "drawdown_1d_pct": np.round(dd_1d, 4),
            "drawdown_5d_pct": np.round(dd_5d, 4),
            "drawdown_velocity": np.round(dd_velocity, 4),
            "portfolio_volatility_10d": np.round(vol_10d, 4),
            "pgr_plr_spread": np.round(pgr_plr_spread, 4),
            "trades_last_7d": trades_last_7d.astype(int),
            "sell_concentration_ratio": np.round(sell_concentration, 4),
            "confirmed_fear_count_30d": confirmed_fear_30d.astype(int),
            "review_skip_rate_30d": np.round(review_skip_rate, 4),
            "days_since_last_loss_realized": np.round(days_since_loss, 2),
            "explicit_fear_intent": explicit_fear_intent.astype(int),
            "risk_tolerance_ordinal": risk_tolerance.astype(int),
            "horizon_mismatch_flag": horizon_mismatch.astype(int),
            "news_sentiment_score": np.round(news_sentiment, 4),
            "label_high_behavioral_risk": y_emotional_risk.astype(int),
        }
    )

    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(save_path, index=False)

    return df


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "data" / "behavioral_calibrated_v1.csv"
    dataset = generate_calibrated_behavioral_dataset(save_path=out)
    pos_rate = dataset["label_high_behavioral_risk"].mean()
    print(f"Generated {len(dataset)} rows -> {out} (positive rate: {pos_rate:.2%})")
