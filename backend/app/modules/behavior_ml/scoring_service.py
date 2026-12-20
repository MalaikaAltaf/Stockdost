"""Production ML Behavioral Risk Scoring Service with TreeSHAP & SRS Safety Gate.

Base papers:
- Lundberg et al. (2020), Nature Machine Intelligence (TreeSHAP local explanations)
- Odean (1998), Journal of Finance (Disposition effect features)
- Lippi, Calegari, & Rossi (2026), IJBM (Risk tolerance calibration)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
import warnings

import joblib
import numpy as np
import pandas as pd
import shap

warnings.filterwarnings(
    "ignore",
    message="LightGBM binary classifier with TreeExplainer shap values output has changed",
)

from .schemas import (
    AssessmentContext,
    BehavioralAssessmentResult,
    BehavioralFeatureVector,
    InterventionPolicy,
    ReviewReason,
    ShapFactorExplanation,
)

DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[3]
    / "ml_pipeline"
    / "artifacts"
    / "behavioral_lgbm_v1.joblib"
)

# Observable, non-diagnostic English & Urdu labels (SRS FR-20: never infer mental state)
FEATURE_LABELS: dict[str, tuple[str, str]] = {
    "drawdown_1d_pct": ("Recent 1-day portfolio drop", "حالیہ 1 دن کی پورٹ فولیو کمی"),
    "drawdown_5d_pct": ("5-day cumulative portfolio drop", "5 دن کی مجموعی پورٹ فولیو کمی"),
    "drawdown_velocity": ("Speed of drop vs normal volatility", "معمول کے اتار چڑھاؤ کے مقابلے میں کمی کی رفتار"),
    "portfolio_volatility_10d": ("10-day portfolio volatility", "10 دن کا پورٹ فولیو اتار چڑھاؤ"),
    "pgr_plr_spread": ("Gain vs loss realization pattern", "منافع اور نقصان بک کرنے کا رجحان"),
    "trades_last_7d": ("Recent 7-day trading frequency", "گزشتہ 7 دنوں میں ٹریڈز کی تعداد"),
    "sell_concentration_ratio": ("Share of portfolio being sold", "فروخت کیے جانے والے پورٹ فولیو کا تناسب"),
    "confirmed_fear_count_30d": ("User-confirmed fear reviews (30d)", "گزشتہ 30 دنوں میں خوف سے متعلق ریویوز"),
    "review_skip_rate_30d": ("Recent review skip rate", "حالیہ ریویو چھوڑنے کی شرح"),
    "days_since_last_loss_realized": ("Recency of last realized loss", "آخری نقصان بک کیے جانے کا وقفہ"),
    "explicit_fear_intent": ("User selected market-fear reason", "صارف نے مارکیٹ کے خوف کی وجہ منتخب کی"),
    "risk_tolerance_ordinal": ("Self-reported risk tolerance", "صارف کی بیان کردہ رسک برداشت"),
    "horizon_mismatch_flag": ("Short-term exit vs long-term goal", "طویل مدتی ہدف کے مقابلے میں فوری فروخت"),
    "news_sentiment_score": ("Recent attributed news sentiment", "حالیہ مصدقہ خبروں کا رجحان"),
}

NON_PANIC_REASONS = {
    ReviewReason.PERSONAL_FINANCIAL_NEED,
    ReviewReason.PLANNED_STRATEGY,
    ReviewReason.COMPANY_NEWS,
}


class BehavioralScoringService:
    """Combines deterministic SRS safety overrides with LightGBM + TreeSHAP scoring."""

    def __init__(self, model_path: Path | None = None) -> None:
        self.model_path = model_path or DEFAULT_MODEL_PATH
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Trained ML model artifact not found at {self.model_path}. "
                "Run backend/ml_pipeline/train_behavioral_model.py first."
            )
        bundle: dict[str, Any] = joblib.load(self.model_path)
        self.model_version: str = bundle["model_version"]
        self.feature_columns: list[str] = bundle["feature_columns"]
        self.model = bundle["model"]
        self.explainer = shap.TreeExplainer(self.model)

    def _explain_top_factors(
        self,
        row_df: pd.DataFrame,
        features: BehavioralFeatureVector,
        top_k: int = 3,
    ) -> list[ShapFactorExplanation]:
        shap_values = self.explainer.shap_values(row_df)
        if isinstance(shap_values, list):
            # Binary classifier returning [neg_class, pos_class]
            vals = np.asarray(shap_values[1])[0]
        else:
            vals = np.asarray(shap_values)[0]

        feature_dict = features.model_dump()
        ranked_indices = np.argsort(np.abs(vals))[::-1][:top_k]

        explanations: list[ShapFactorExplanation] = []
        for idx in ranked_indices:
            feat_name = self.feature_columns[int(idx)]
            contrib = float(vals[int(idx)])
            en_label, ur_label = FEATURE_LABELS.get(feat_name, (feat_name, feat_name))
            explanations.append(
                ShapFactorExplanation(
                    feature=feat_name,
                    value=round(float(feature_dict[feat_name]), 4),
                    shap_contribution=round(contrib, 4),
                    direction="increases_risk" if contrib >= 0 else "reduces_risk",
                    label_en=en_label,
                    label_ur=ur_label,
                )
            )
        return explanations

    def evaluate(self, ctx: AssessmentContext) -> BehavioralAssessmentResult:
        """Evaluate behavioral review state under strict SRS §7.1 safety precedence."""
        snapshot = ctx.features.model_dump()

        # Priority 1: Coaching disabled (FR-03, FR-23)
        if not ctx.coaching_enabled:
            return BehavioralAssessmentResult(
                model_version=self.model_version,
                score=None,
                raw_probability=None,
                policy=InterventionPolicy.COACHING_DISABLED,
                allow_trade_execution=True,
                override_reason="User opted out of personalized behavioral coaching.",
                feature_snapshot=snapshot,
            )

        # Priority 2: Stale or missing valuation data (NFR-07, SRS §7.1)
        if not ctx.valuation_complete_and_fresh:
            return BehavioralAssessmentResult(
                model_version=self.model_version,
                score=None,
                raw_probability=None,
                policy=InterventionPolicy.DATA_UNAVAILABLE,
                allow_trade_execution=True,
                override_reason="Valuation evidence is incomplete or stale; scoring suppressed.",
                feature_snapshot=snapshot,
            )

        # Priority 3: Major verified corporate/macro news (FR-21, SRS §7.1)
        if ctx.major_verified_news_active:
            return BehavioralAssessmentResult(
                model_version=self.model_version,
                score=None,
                raw_probability=None,
                policy=InterventionPolicy.INFO_ONLY_MAJOR_NEWS,
                allow_trade_execution=True,
                override_reason="Major verified news active; routed to information-only mode.",
                feature_snapshot=snapshot,
            )

        # Priority 4: Personal need, planned strategy, or company news (never label as panic)
        if ctx.user_reason in NON_PANIC_REASONS:
            return BehavioralAssessmentResult(
                model_version=self.model_version,
                score=None,
                raw_probability=None,
                policy=InterventionPolicy.NEUTRAL_REFLECTION,
                allow_trade_execution=True,
                override_reason=(
                    f"User reason '{ctx.user_reason.value}' routes to neutral reflection without panic scoring."
                ),
                feature_snapshot=snapshot,
            )

        # ML Inference: LightGBM calibrated probability -> 0..100 score + TreeSHAP
        row_df = pd.DataFrame([ctx.features.to_model_row()], columns=self.feature_columns)
        prob = float(self.model.predict_proba(row_df)[0, 1])
        score = int(round(max(0.0, min(100.0, prob * 100.0))))
        top_factors = self._explain_top_factors(row_df, ctx.features, top_k=3)

        # SRS §7.1 safeguard: unanswered intent allows neutral check-in at most (cap automatic policy)
        if ctx.user_reason in {ReviewReason.UNKNOWN, ReviewReason.PREFER_NOT_TO_SAY, ReviewReason.OTHER}:
            if score >= 40:
                policy = InterventionPolicy.GENTLE_CHECK_IN
            else:
                policy = InterventionPolicy.ROUTINE_MONITORING
        else:
            if score >= 70:
                policy = InterventionPolicy.VOLUNTARY_GUIDED_REVIEW
            elif score >= 40:
                policy = InterventionPolicy.GENTLE_CHECK_IN
            else:
                policy = InterventionPolicy.ROUTINE_MONITORING

        return BehavioralAssessmentResult(
            model_version=self.model_version,
            score=score,
            raw_probability=round(prob, 4),
            policy=policy,
            allow_trade_execution=True,
            top_factors=top_factors,
            feature_snapshot=snapshot,
        )
