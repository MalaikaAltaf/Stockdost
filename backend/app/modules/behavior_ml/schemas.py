"""Typed Pydantic v2 schemas for StockDost's ML Behavioral Risk Engine."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ReviewReason(str, Enum):
    MARKET_FEAR = "market_fear"
    PERSONAL_FINANCIAL_NEED = "personal_financial_need"
    PLANNED_STRATEGY = "planned_strategy"
    COMPANY_NEWS = "company_news"
    OTHER = "other"
    PREFER_NOT_TO_SAY = "prefer_not_to_say"
    UNKNOWN = "unknown"


class InterventionPolicy(str, Enum):
    COACHING_DISABLED = "coaching_disabled"
    DATA_UNAVAILABLE = "data_unavailable"
    INFO_ONLY_MAJOR_NEWS = "info_only_major_news"
    NEUTRAL_REFLECTION = "neutral_reflection"
    VOLUNTARY_GUIDED_REVIEW = "voluntary_guided_review"
    GENTLE_CHECK_IN = "gentle_check_in"
    ROUTINE_MONITORING = "routine_monitoring"


class TradeRecord(BaseModel):
    symbol: str
    side: str = Field(..., pattern="^(BUY|SELL)$")
    quantity: int = Field(..., gt=0)
    price: Decimal = Field(..., gt=0)
    avg_cost_at_trade: Decimal = Field(..., ge=0)
    executed_at: datetime


class PositionSnapshot(BaseModel):
    symbol: str
    quantity: int = Field(..., ge=0)
    avg_cost: Decimal = Field(..., ge=0)
    current_price: Decimal = Field(..., gt=0)


class BehavioralFeatureVector(BaseModel):
    """14 research-backed observable features (zero inferred mental state)."""

    # Drawdown & velocity (Elkind & Lo, 2022)
    drawdown_1d_pct: float = Field(..., ge=0.0, le=100.0)
    drawdown_5d_pct: float = Field(..., ge=0.0, le=100.0)
    drawdown_velocity: float = Field(..., ge=0.0)
    portfolio_volatility_10d: float = Field(..., ge=0.0)

    # Disposition effect & trading activity (Odean, 1998)
    pgr_plr_spread: float = Field(..., ge=-1.0, le=1.0)
    trades_last_7d: int = Field(..., ge=0)
    sell_concentration_ratio: float = Field(..., ge=0.0, le=1.0)

    # Explicit user history (SRS FR-22)
    confirmed_fear_count_30d: int = Field(..., ge=0)
    review_skip_rate_30d: float = Field(..., ge=0.0, le=1.0)
    days_since_last_loss_realized: float = Field(..., ge=0.0)

    # Context & user profile (Lippi et al., 2026; Huang et al., 2023)
    explicit_fear_intent: int = Field(..., ge=0, le=1)
    risk_tolerance_ordinal: int = Field(..., ge=1, le=3)  # 1=Low, 2=Medium, 3=High
    horizon_mismatch_flag: int = Field(..., ge=0, le=1)
    news_sentiment_score: float = Field(..., ge=-1.0, le=1.0)

    def to_model_row(self) -> list[float]:
        return [
            float(self.drawdown_1d_pct),
            float(self.drawdown_5d_pct),
            float(self.drawdown_velocity),
            float(self.portfolio_volatility_10d),
            float(self.pgr_plr_spread),
            float(self.trades_last_7d),
            float(self.sell_concentration_ratio),
            float(self.confirmed_fear_count_30d),
            float(self.review_skip_rate_30d),
            float(self.days_since_last_loss_realized),
            float(self.explicit_fear_intent),
            float(self.risk_tolerance_ordinal),
            float(self.horizon_mismatch_flag),
            float(self.news_sentiment_score),
        ]

    @classmethod
    def feature_names(cls) -> list[str]:
        return [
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


class ShapFactorExplanation(BaseModel):
    feature: str
    value: float
    shap_contribution: float
    direction: str  # "increases_risk" | "reduces_risk"
    label_en: str
    label_ur: str


class AssessmentContext(BaseModel):
    """Inputs to the SRS Safety Gate + ML Behavioral Risk Engine."""

    coaching_enabled: bool = True
    valuation_complete_and_fresh: bool = True
    major_verified_news_active: bool = False
    user_reason: ReviewReason = ReviewReason.UNKNOWN
    is_user_initiated: bool = False
    features: BehavioralFeatureVector


class BehavioralAssessmentResult(BaseModel):
    model_version: str
    score: int | None = Field(default=None, ge=0, le=100)
    raw_probability: float | None = Field(default=None, ge=0.0, le=1.0)
    policy: InterventionPolicy
    allow_trade_execution: bool = True  # SRS invariant: NEVER lock trades
    override_reason: str | None = None
    top_factors: list[ShapFactorExplanation] = Field(default_factory=list)
    feature_snapshot: dict[str, Any] = Field(default_factory=dict)
