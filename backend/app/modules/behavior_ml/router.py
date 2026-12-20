"""Authenticated API endpoint for StockDost's ML Behavioral Risk Engine."""

from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.deps import AuthenticatedPrincipal, get_current_principal
from app.modules.auth.models import UserProfile
from .schemas import AssessmentContext, BehavioralAssessmentResult
from .scoring_service import BehavioralScoringService

behavior_router = APIRouter(prefix="/behavior", tags=["behavior_ml"])


@lru_cache
def _get_scoring_service() -> BehavioralScoringService:
    return BehavioralScoringService()


@behavior_router.post("/evaluate", response_model=BehavioralAssessmentResult)
def evaluate_behavior(
    ctx: AssessmentContext,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> BehavioralAssessmentResult:
    """Evaluate behavioral risk using LightGBM + TreeSHAP under SRS safety gates.

    Automatically honors the authenticated user's persisted `coaching_consent` (FR-03).
    """
    profile = db.query(UserProfile).filter(UserProfile.user_id == principal.user.id).first()
    effective_coaching = bool(ctx.coaching_enabled and (profile.coaching_consent if profile else False))
    effective_ctx = ctx.model_copy(update={"coaching_enabled": effective_coaching})
    return _get_scoring_service().evaluate(effective_ctx)
