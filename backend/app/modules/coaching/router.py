"""Behavioral Decision Review, Journal/Memory CRUD, and Grounded AI Coach routes (SRS §5, §10)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.admin.router import get_or_create_policy
from app.modules.auth.deps import AuthenticatedPrincipal, get_current_principal
from app.modules.auth.models import UserProfile
from app.modules.behavior_ml.feature_extractor import extract_behavioral_features
from app.modules.behavior_ml.schemas import (
    AssessmentContext,
    PositionSnapshot,
    TradeRecord,
)
from app.modules.behavior_ml.scoring_service import BehavioralScoringService
from app.modules.market.models import Instrument
from app.modules.market.news import NewsEvent
from app.modules.portfolio.models import Portfolio, PortfolioSnapshot, Position, Trade
from app.modules.portfolio.service import compute_portfolio_summary, get_latest_quote
from .gemini_adapter import GeminiCoachAdapter
from .models import BehavioralAssessment, ChatMessage, ChatThread, DecisionJournal
from .schemas import (
    ChatMessageCreateRequest,
    ChatMessageResponse,
    ChatThreadCreateRequest,
    ChatThreadResponse,
    CoachStructuredOutput,
    DecisionCreateRequest,
    DecisionItemResponse,
    DecisionReviewRequest,
    DecisionReviewResponse,
)

coaching_router = APIRouter(tags=["coaching"])

_RISK_MAP = {"low": 1, "medium": 2, "high": 3}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@lru_cache
def _get_ml_service() -> BehavioralScoringService:
    return BehavioralScoringService()


def get_coach_adapter() -> GeminiCoachAdapter:
    return GeminiCoachAdapter()


@coaching_router.post("/portfolios/{portfolio_id}/reviews", response_model=DecisionReviewResponse)
def review_portfolio_decision(
    portfolio_id: str,
    payload: DecisionReviewRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> DecisionReviewResponse:
    """Voluntary Review My Decision flow (SRS FR-19..21) powered by LightGBM + TreeSHAP."""
    portfolio = db.query(Portfolio).filter(Portfolio.id == portfolio_id).first()
    if portfolio is None:
        raise ApiError(404, "portfolio_not_found", "Portfolio not found.")
    if portfolio.user_id != principal.user.id:
        raise ApiError(403, "forbidden", "Access denied to this portfolio.")

    profile = db.query(UserProfile).filter(UserProfile.user_id == principal.user.id).first()
    summary = compute_portfolio_summary(db, portfolio)
    now = _utcnow()

    # Load portfolio trades & positions for Odean PGR/PLR + drawdown velocity
    db_trades = db.query(Trade).filter(Trade.portfolio_id == portfolio.id).all()
    inst_map = {i.id: i.symbol for i in db.query(Instrument).all()}
    trade_records = [
        TradeRecord(
            symbol=inst_map.get(t.instrument_id, ""),
            side=t.side,
            quantity=t.quantity,
            price=Decimal(t.price),
            avg_cost_at_trade=Decimal(t.price),
            executed_at=_as_utc(t.executed_at),
        )
        for t in db_trades
    ]

    db_positions = db.query(Position).filter(Position.portfolio_id == portfolio.id, Position.quantity > 0).all()
    pos_snaps: list[PositionSnapshot] = []
    for p in db_positions:
        q = get_latest_quote(db, p.instrument_id)
        if q is not None:
            pos_snaps.append(
                PositionSnapshot(
                    symbol=inst_map.get(p.instrument_id, ""),
                    quantity=p.quantity,
                    avg_cost=Decimal(p.avg_cost),
                    current_price=Decimal(q.price),
                )
            )

    snaps = (
        db.query(PortfolioSnapshot)
        .filter(PortfolioSnapshot.portfolio_id == portfolio.id)
        .order_by(PortfolioSnapshot.as_of.desc())
        .limit(10)
        .all()
    )
    eq_now = float(Decimal(summary.equity)) if summary.equity is not None else float(Decimal(portfolio.starting_cash))
    eq_series = [float(Decimal(s.equity)) for s in reversed(snaps)] or [float(Decimal(portfolio.starting_cash)), eq_now]
    eq_1d = eq_series[-2] if len(eq_series) >= 2 else float(Decimal(portfolio.starting_cash))
    eq_5d = eq_series[0] if eq_series else eq_1d

    thirty_days_ago = now - timedelta(days=30)
    fear_count_30d = (
        db.query(DecisionJournal)
        .filter(
            DecisionJournal.user_id == principal.user.id,
            DecisionJournal.reason == "market_fear",
            DecisionJournal.created_at >= thirty_days_ago,
        )
        .count()
    )

    recent_news = db.query(NewsEvent).order_by(NewsEvent.published_at.desc()).limit(5).all()
    major_news_active = any(n.major_flag for n in recent_news[:2])
    avg_news_sent = (
        sum(n.sentiment_score for n in recent_news) / len(recent_news) if recent_news else 0.0
    )
    evidence_ids = [f"news:{n.external_id}" for n in recent_news[:3]]

    feats = extract_behavioral_features(
        now=now,
        current_equity=eq_now,
        equity_1d_ago=eq_1d,
        equity_5d_ago=eq_5d,
        recent_equity_10d=eq_series,
        trades=trade_records,
        open_positions=pos_snaps,
        proposed_sell_value=payload.proposed_sell_value,
        confirmed_fear_count_30d=fear_count_30d,
        review_skip_rate_30d=0.0,
        user_reason=payload.reason,
        risk_tolerance_ordinal=_RISK_MAP.get(profile.risk_tolerance if profile else "medium", 2),
        horizon_years=float(profile.horizon_years if profile else 5),
        news_sentiment_score=avg_news_sent,
    )

    assessment = _get_ml_service().evaluate(
        AssessmentContext(
            coaching_enabled=bool(profile.coaching_consent if profile else False),
            valuation_complete_and_fresh=(summary.completeness == "complete"),
            major_verified_news_active=major_news_active,
            user_reason=payload.reason,
            is_user_initiated=True,
            features=feats,
        )
    )

    record = BehavioralAssessment(
        user_id=principal.user.id,
        portfolio_id=portfolio.id,
        model_version=assessment.model_version,
        score=assessment.score,
        policy=assessment.policy.value,
        inputs_json=json.dumps(assessment.feature_snapshot),
        factors_json=json.dumps([f.model_dump() for f in assessment.top_factors]),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    locale = profile.locale if profile else "en"
    guidance = (
        "یہ جائزہ صرف آپ کی مدد کے لیے ہے؛ آپ اپنا سمولیشن فیصلہ خود کر سکتے ہیں۔"
        if locale == "ur"
        else "This voluntary review highlights observable portfolio factors; you remain free to proceed or skip."
    )
    questions = (
        [
            "کیا یہ اقدام آپ کے طویل مدتی ہدف کے مطابق ہے؟",
            "کیا آپ نے حالیہ مصدقہ خبروں اور اپنے دستیاب کیش کا جائزہ لے لیا ہے؟",
        ]
        if locale == "ur"
        else [
            "Does this decision match your stated investment horizon?",
            "Have you reviewed the attributed news and your current allocation?",
        ]
    )

    return DecisionReviewResponse(
        assessment_id=record.id,
        assessment=assessment,
        attributed_evidence_ids=evidence_ids,
        guidance_summary=guidance,
        reflection_questions=questions,
    )


@coaching_router.post("/decisions", response_model=DecisionItemResponse, status_code=status.HTTP_201_CREATED)
def create_decision(
    payload: DecisionCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> DecisionItemResponse:
    portfolio = db.query(Portfolio).filter(Portfolio.id == payload.portfolio_id).first()
    if portfolio is None or portfolio.user_id != principal.user.id:
        raise ApiError(404, "portfolio_not_found", "Portfolio not found.")

    entry = DecisionJournal(
        user_id=principal.user.id,
        portfolio_id=portfolio.id,
        assessment_id=payload.assessment_id,
        intent=payload.intent,
        reason=payload.reason.value,
        confirmed_action=payload.confirmed_action,
        reflection=payload.reflection.strip(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return DecisionItemResponse(
        id=entry.id,
        portfolio_id=entry.portfolio_id,
        assessment_id=entry.assessment_id,
        intent=entry.intent,
        reason=entry.reason,
        confirmed_action=entry.confirmed_action,
        reflection=entry.reflection,
        created_at=_as_utc(entry.created_at),
    )


@coaching_router.get("/decisions", response_model=list[DecisionItemResponse])
def list_decisions(
    portfolio_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[DecisionItemResponse]:
    q = db.query(DecisionJournal).filter(
        DecisionJournal.user_id == principal.user.id,
        DecisionJournal.replay_id.is_(None),
    )
    if portfolio_id:
        q = q.filter(DecisionJournal.portfolio_id == portfolio_id)
    rows = q.order_by(DecisionJournal.created_at.desc()).limit(limit).all()
    return [
        DecisionItemResponse(
            id=r.id,
            portfolio_id=r.portfolio_id,
            assessment_id=r.assessment_id,
            intent=r.intent,
            reason=r.reason,
            confirmed_action=r.confirmed_action,
            reflection=r.reflection,
            created_at=_as_utc(r.created_at),
        )
        for r in rows
    ]


@coaching_router.delete("/decisions/{decision_id}", status_code=status.HTTP_200_OK)
def delete_decision(
    decision_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    entry = db.query(DecisionJournal).filter(DecisionJournal.id == decision_id).first()
    if entry is None:
        raise ApiError(404, "decision_not_found", "Decision entry not found.")
    if entry.user_id != principal.user.id:
        raise ApiError(403, "forbidden", "Access denied to this decision entry.")
    db.delete(entry)
    db.commit()
    return {"status": "deleted"}


@coaching_router.post("/chat/threads", response_model=ChatThreadResponse, status_code=status.HTTP_201_CREATED)
def create_chat_thread(
    payload: ChatThreadCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ChatThreadResponse:
    thread = ChatThread(
        user_id=principal.user.id,
        title=payload.title.strip(),
        replay_id=payload.replay_id,
    )
    db.add(thread)
    db.commit()
    db.refresh(thread)
    return ChatThreadResponse(
        id=thread.id,
        title=thread.title,
        replay_id=thread.replay_id,
        created_at=_as_utc(thread.created_at),
    )


@coaching_router.get("/chat/threads/{thread_id}/messages", response_model=list[ChatMessageResponse])
def list_thread_messages(
    thread_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ChatMessageResponse]:
    thread = db.query(ChatThread).filter(ChatThread.id == thread_id).first()
    if thread is None:
        raise ApiError(404, "thread_not_found", "Chat thread not found.")
    if thread.user_id != principal.user.id:
        raise ApiError(403, "forbidden", "Access denied to this chat thread.")

    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.thread_id == thread.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return [
        ChatMessageResponse(
            id=m.id,
            thread_id=m.thread_id,
            role=m.role,
            content=m.content,
            structured=CoachStructuredOutput.model_validate_json(m.structured_json)
            if m.structured_json
            else None,
            evidence_ids=json.loads(m.evidence_ids_json),
            status=m.status,
            feedback=m.feedback,
            created_at=_as_utc(m.created_at),
        )
        for m in msgs
    ]


@coaching_router.post(
    "/chat/threads/{thread_id}/messages",
    response_model=ChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def send_chat_message(
    thread_id: str,
    payload: ChatMessageCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
    adapter: GeminiCoachAdapter = Depends(get_coach_adapter),
) -> ChatMessageResponse:
    thread = db.query(ChatThread).filter(ChatThread.id == thread_id).first()
    if thread is None:
        raise ApiError(404, "thread_not_found", "Chat thread not found.")
    if thread.user_id != principal.user.id:
        raise ApiError(403, "forbidden", "Access denied to this chat thread.")

    profile = db.query(UserProfile).filter(UserProfile.user_id == principal.user.id).first()
    locale = payload.locale or (profile.locale if profile else "en")

    # Store user message
    user_msg = ChatMessage(
        thread_id=thread.id,
        role="user",
        content=payload.message.strip(),
        status="received",
    )
    db.add(user_msg)
    db.flush()

    # Build approved portfolio & news facts (zero secrets, zero cross-user data — FR-26)
    approved_facts: dict[str, object] = {
        "simulation_mode": True,
        "goal": profile.goal if profile else None,
        "horizon_years": profile.horizon_years if profile else 5,
        "risk_tolerance": profile.risk_tolerance if profile else "medium",
    }
    allowed_evidence_ids: list[str] = []

    if payload.portfolio_id:
        port = db.query(Portfolio).filter(
            Portfolio.id == payload.portfolio_id, Portfolio.user_id == principal.user.id
        ).first()
        if port is not None:
            summary = compute_portfolio_summary(db, port)
            approved_facts["portfolio"] = {
                "mode": summary.mode,
                "equity": summary.equity,
                "cash": summary.cash,
                "unrealized_pnl": summary.unrealized_pnl,
                "completeness": summary.completeness,
            }
            allowed_evidence_ids.append(f"portfolio:{port.id}")

    news_rows = db.query(NewsEvent).order_by(NewsEvent.published_at.desc()).limit(3).all()
    approved_facts["attributed_news"] = [
        {
            "evidence_id": f"news:{n.external_id}",
            "source": n.source,
            "published_at": _as_utc(n.published_at).isoformat(),
            "title": n.title,
        }
        for n in news_rows
    ]
    allowed_evidence_ids.extend([f"news:{n.external_id}" for n in news_rows])

    # Explicit memory retrieval ONLY when coaching_consent is enabled (FR-22, FR-23, T-07)
    memory_entries: list[dict[str, str]] = []
    if profile and profile.coaching_consent:
        recent_decisions = (
            db.query(DecisionJournal)
            .filter(
                DecisionJournal.user_id == principal.user.id,
                DecisionJournal.replay_id.is_(None),
            )
            .order_by(DecisionJournal.created_at.desc())
            .limit(5)
            .all()
        )
        memory_entries = [
            {
                "decision_id": d.id,
                "intent": d.intent,
                "reason": d.reason,
                "reflection": d.reflection,
            }
            for d in recent_decisions
        ]
        allowed_evidence_ids.extend([f"decision:{d.id}" for d in recent_decisions])

    policy = get_or_create_policy(db)
    structured = adapter.generate_coaching_response(
        user_message=payload.message,
        locale=locale,
        approved_facts=approved_facts,
        allowed_evidence_ids=allowed_evidence_ids,
        memory_entries=memory_entries,
        allow_live_call=policy.ai_enabled,
    )

    assistant_msg = ChatMessage(
        thread_id=thread.id,
        role="assistant",
        content=structured.summary,
        structured_json=structured.model_dump_json(),
        evidence_ids_json=json.dumps(structured.evidence_ids),
        status="fallback" if structured.used_fallback else "validated",
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return ChatMessageResponse(
        id=assistant_msg.id,
        thread_id=assistant_msg.thread_id,
        role=assistant_msg.role,
        content=assistant_msg.content,
        structured=structured,
        evidence_ids=structured.evidence_ids,
        status=assistant_msg.status,
        feedback=assistant_msg.feedback,
        created_at=_as_utc(assistant_msg.created_at),
    )


class FeedbackRequest(BaseModel):
    feedback: str = Field(..., pattern="^(helpful|unhelpful)$")


@coaching_router.post("/chat/messages/{message_id}/feedback", status_code=status.HTTP_200_OK)
def submit_message_feedback(
    message_id: str,
    payload: FeedbackRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    msg = db.query(ChatMessage).filter(ChatMessage.id == message_id).first()
    if msg is None:
        raise ApiError(404, "message_not_found", "Message not found.")
    thread = db.query(ChatThread).filter(ChatThread.id == msg.thread_id).first()
    if thread is None or thread.user_id != principal.user.id:
        raise ApiError(403, "forbidden", "Access denied.")
    msg.feedback = payload.feedback
    db.commit()
    return {"status": "feedback_recorded", "feedback": payload.feedback}
