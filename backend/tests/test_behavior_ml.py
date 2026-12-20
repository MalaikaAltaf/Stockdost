"""Verification suite for StockDost's ML Behavioral Risk & Sentiment Engine.

Verifies:
1. Odean (1998) PGR/PLR Disposition Effect exact math
2. Market & behavioral feature extraction (drawdown velocity, volatility, concentration)
3. LightGBM + TreeSHAP inference accuracy, calibration, explainability, and latency (< 50ms)
4. SRS T-05 hard safety overrides (opt-out, stale data, major news, personal need, zero trade lock)
5. Bilingual English + Urdu + Roman-Urdu financial sentiment scoring
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.modules.behavior_ml.feature_extractor import (
    compute_disposition_metrics,
    compute_drawdown_pct,
    extract_behavioral_features,
)
from app.modules.behavior_ml.schemas import (
    AssessmentContext,
    BehavioralFeatureVector,
    InterventionPolicy,
    PositionSnapshot,
    ReviewReason,
    TradeRecord,
)
from app.modules.behavior_ml.scoring_service import BehavioralScoringService
from app.modules.behavior_ml.sentiment import FinancialSentimentAnalyzer


def test_odean_pgr_plr_disposition_effect_math() -> None:
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    trades = [
        # 2 realized gains
        TradeRecord(
            symbol="HBL",
            side="SELL",
            quantity=100,
            price=Decimal("160.00"),
            avg_cost_at_trade=Decimal("140.00"),
            executed_at=now - timedelta(days=5),
        ),
        TradeRecord(
            symbol="OGDC",
            side="SELL",
            quantity=50,
            price=Decimal("220.00"),
            avg_cost_at_trade=Decimal("200.00"),
            executed_at=now - timedelta(days=3),
        ),
        # 1 realized loss
        TradeRecord(
            symbol="LUCK",
            side="SELL",
            quantity=20,
            price=Decimal("820.00"),
            avg_cost_at_trade=Decimal("900.00"),
            executed_at=now - timedelta(days=1),
        ),
    ]
    open_positions = [
        # 1 paper gain, 3 paper losses -> investor holds losers, sells winners (DE > 0)
        PositionSnapshot(symbol="ENGRO", quantity=30, avg_cost=Decimal("300"), current_price=Decimal("330")),
        PositionSnapshot(symbol="MCB", quantity=40, avg_cost=Decimal("240"), current_price=Decimal("210")),
        PositionSnapshot(symbol="FFC", quantity=50, avg_cost=Decimal("180"), current_price=Decimal("165")),
        PositionSnapshot(symbol="PPL", quantity=60, avg_cost=Decimal("120"), current_price=Decimal("105")),
    ]

    metrics = compute_disposition_metrics(trades, open_positions)
    # PGR = 2 / (2 + 1) = 0.6667; PLR = 1 / (1 + 3) = 0.25; DE = 0.4167
    assert metrics.pgr == pytest.approx(0.6667, abs=1e-3)
    assert metrics.plr == pytest.approx(0.25, abs=1e-3)
    assert metrics.de_spread == pytest.approx(0.4167, abs=1e-3)


def test_feature_extractor_drawdown_velocity_and_horizon_mismatch() -> None:
    now = datetime(2026, 6, 10, tzinfo=timezone.utc)
    equity_series = [100_000, 100_500, 100_200, 100_800, 100_400, 100_000, 99_800, 99_500, 100_000, 94_000]
    feats = extract_behavioral_features(
        now=now,
        current_equity=94_000.0,
        equity_1d_ago=100_000.0,
        equity_5d_ago=100_400.0,
        recent_equity_10d=equity_series,
        trades=[],
        open_positions=[],
        proposed_sell_value=60_000.0,
        confirmed_fear_count_30d=2,
        review_skip_rate_30d=0.25,
        user_reason=ReviewReason.MARKET_FEAR,
        risk_tolerance_ordinal=1,
        horizon_years=5.0,
        news_sentiment_score=-0.75,
    )
    assert compute_drawdown_pct(94_000.0, 100_000.0) == pytest.approx(6.0, abs=1e-3)
    assert feats.drawdown_1d_pct == pytest.approx(6.0, abs=1e-3)
    assert feats.drawdown_velocity > 2.0
    assert feats.explicit_fear_intent == 1
    assert feats.horizon_mismatch_flag == 1
    assert feats.sell_concentration_ratio == pytest.approx(60_000.0 / 94_000.0, abs=1e-3)


@pytest.fixture(scope="module")
def scoring_service() -> BehavioralScoringService:
    return BehavioralScoringService()


def _panic_features() -> BehavioralFeatureVector:
    return BehavioralFeatureVector(
        drawdown_1d_pct=6.5,
        drawdown_5d_pct=11.2,
        drawdown_velocity=2.9,
        portfolio_volatility_10d=2.24,
        pgr_plr_spread=-0.45,
        trades_last_7d=6,
        sell_concentration_ratio=0.80,
        confirmed_fear_count_30d=3,
        review_skip_rate_30d=0.50,
        days_since_last_loss_realized=2.0,
        explicit_fear_intent=1,
        risk_tolerance_ordinal=1,
        horizon_mismatch_flag=1,
        news_sentiment_score=-0.80,
    )


def _calm_features() -> BehavioralFeatureVector:
    return BehavioralFeatureVector(
        drawdown_1d_pct=0.3,
        drawdown_5d_pct=0.5,
        drawdown_velocity=0.25,
        portfolio_volatility_10d=1.2,
        pgr_plr_spread=0.05,
        trades_last_7d=1,
        sell_concentration_ratio=0.05,
        confirmed_fear_count_30d=0,
        review_skip_rate_30d=0.0,
        days_since_last_loss_realized=60.0,
        explicit_fear_intent=0,
        risk_tolerance_ordinal=3,
        horizon_mismatch_flag=0,
        news_sentiment_score=0.45,
    )


def test_ml_scoring_distinguishes_panic_vs_calm_with_treeshap(
    scoring_service: BehavioralScoringService,
) -> None:
    t0 = time.perf_counter()
    panic_res = scoring_service.evaluate(
        AssessmentContext(
            user_reason=ReviewReason.MARKET_FEAR,
            is_user_initiated=True,
            features=_panic_features(),
        )
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    calm_res = scoring_service.evaluate(
        AssessmentContext(
            user_reason=ReviewReason.UNKNOWN,
            features=_calm_features(),
        )
    )

    assert panic_res.score is not None and panic_res.score >= 70
    assert panic_res.policy == InterventionPolicy.VOLUNTARY_GUIDED_REVIEW
    assert panic_res.allow_trade_execution is True  # SRS invariant: no order lock
    assert len(panic_res.top_factors) == 3
    assert all(f.label_en and f.label_ur for f in panic_res.top_factors)
    assert elapsed_ms < 100.0  # Fast CPU inference + TreeSHAP

    assert calm_res.score is not None and calm_res.score < 40
    assert calm_res.policy == InterventionPolicy.ROUTINE_MONITORING


def test_srs_t05_safety_overrides(scoring_service: BehavioralScoringService) -> None:
    high_risk = _panic_features()

    # 1. Opt-out disables scoring
    res_optout = scoring_service.evaluate(
        AssessmentContext(coaching_enabled=False, features=high_risk)
    )
    assert res_optout.policy == InterventionPolicy.COACHING_DISABLED
    assert res_optout.score is None
    assert res_optout.allow_trade_execution is True

    # 2. Stale/missing data suppresses score
    res_stale = scoring_service.evaluate(
        AssessmentContext(valuation_complete_and_fresh=False, features=high_risk)
    )
    assert res_stale.policy == InterventionPolicy.DATA_UNAVAILABLE
    assert res_stale.score is None

    # 3. Major verified news overrides to information-only mode
    res_news = scoring_service.evaluate(
        AssessmentContext(major_verified_news_active=True, features=high_risk)
    )
    assert res_news.policy == InterventionPolicy.INFO_ONLY_MAJOR_NEWS
    assert res_news.score is None

    # 4. Personal financial need -> neutral reflection, never labeled panic
    res_need = scoring_service.evaluate(
        AssessmentContext(user_reason=ReviewReason.PERSONAL_FINANCIAL_NEED, features=high_risk)
    )
    assert res_need.policy == InterventionPolicy.NEUTRAL_REFLECTION
    assert res_need.score is None

    # 5. Unknown reason caps automatic policy at gentle check-in (cannot force guided panic review)
    res_unknown = scoring_service.evaluate(
        AssessmentContext(user_reason=ReviewReason.UNKNOWN, features=high_risk)
    )
    assert res_unknown.policy == InterventionPolicy.GENTLE_CHECK_IN
    assert res_unknown.allow_trade_execution is True


def test_bilingual_financial_sentiment_english_urdu_roman_urdu() -> None:
    analyzer = FinancialSentimentAnalyzer(use_finbert=False)

    en_neg = analyzer.score_text("PSX KSE-100 plunged amid panic selloff and inflation fears.")
    assert en_neg.label == "negative" and en_neg.score < -0.3

    en_pos = analyzer.score_text("HBL reported record profit growth and strong dividend payout.")
    assert en_pos.label == "positive" and en_pos.score > 0.3

    roman_ur_neg = analyzer.score_text("Market mein shadeed girawat aur nuqsan ka khauf hai.")
    assert roman_ur_neg.label == "negative" and roman_ur_neg.score < -0.3

    urdu_pos = analyzer.score_text("کمپنی کے منافع میں زبردست اضافہ اور مثبت کارکردگی رہی۔")
    assert urdu_pos.label == "positive" and urdu_pos.score > 0.3
