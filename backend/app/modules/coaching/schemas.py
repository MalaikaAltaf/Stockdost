"""Pydantic schemas for Decision Review, Journal/Memory, and Structured AI Coach (SRS FR-19..27)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.modules.behavior_ml.schemas import BehavioralAssessmentResult, ReviewReason


class DecisionReviewRequest(BaseModel):
    intent: str = Field(..., pattern="^(buy|sell|hold)$")
    reason: ReviewReason = ReviewReason.UNKNOWN
    proposed_sell_value: float = Field(default=0.0, ge=0.0)
    instrument_symbol: str | None = None
    reflection: str = Field(default="", max_length=1000)


class DecisionReviewResponse(BaseModel):
    assessment_id: str
    assessment: BehavioralAssessmentResult
    attributed_evidence_ids: list[str]
    guidance_summary: str
    reflection_questions: list[str]


class DecisionCreateRequest(BaseModel):
    portfolio_id: str
    assessment_id: str | None = None
    intent: str = Field(..., pattern="^(buy|sell|hold)$")
    reason: ReviewReason
    confirmed_action: str = Field(default="recorded", max_length=32)
    reflection: str = Field(default="", max_length=1500)


class DecisionItemResponse(BaseModel):
    id: str
    portfolio_id: str
    assessment_id: str | None
    intent: str
    reason: str
    confirmed_action: str
    reflection: str
    created_at: datetime


class CoachStructuredOutput(BaseModel):
    """Mandatory structured LLM response schema (SRS FR-25)."""

    summary: str = Field(..., min_length=10, max_length=1500)
    evidence_ids: list[str] = Field(default_factory=list)
    reflection_questions: list[str] = Field(default_factory=list, max_length=4)
    limitations: str = Field(..., min_length=5, max_length=500)
    safety_flags: list[str] = Field(default_factory=list)
    used_fallback: bool = False
    language: str = Field(default="en", pattern="^(en|ur)$")


class ChatThreadCreateRequest(BaseModel):
    title: str = Field(default="Behavioral Coaching Session", min_length=1, max_length=160)
    replay_id: str | None = None


class ChatThreadResponse(BaseModel):
    id: str
    title: str
    replay_id: str | None
    created_at: datetime


class ChatMessageCreateRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1500)
    portfolio_id: str | None = None
    locale: str | None = Field(default=None, pattern="^(en|ur)$")


class ChatMessageResponse(BaseModel):
    id: str
    thread_id: str
    role: str
    content: str
    structured: CoachStructuredOutput | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    status: str
    feedback: str | None = None
    created_at: datetime
