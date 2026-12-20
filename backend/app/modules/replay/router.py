"""Isolated Historical Replay API routes (SRS FR-28..32, §10, T-08)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.auth.deps import AuthenticatedPrincipal, get_current_principal
from app.modules.market.models import Instrument
from app.modules.portfolio.models import Portfolio, Position, Trade
from .models import REPLAY_SCENARIOS, ReplaySession

replay_router = APIRouter(prefix="/replays", tags=["replay"])
Q4 = Decimal("0.0001")


def _q4(v: Decimal) -> Decimal:
    return v.quantize(Q4, rounding=ROUND_HALF_UP)


def _parse_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ReplayStartRequest(BaseModel):
    scenario_id: str = Field(default="psx_crash_rally_v1")
    starting_cash: Decimal = Field(default=Decimal("50000.0000"), gt=Decimal("0"))


class ReplayTradeRequest(BaseModel):
    side: str = Field(..., pattern="^(BUY|SELL)$")
    symbol: str = Field(..., min_length=1, max_length=16)
    quantity: int = Field(..., gt=0)


class ReplayStateResponse(BaseModel):
    replay_id: str
    scenario_id: str
    source_mode: str = "replay_fixture"
    state: str
    step_index: int
    total_steps: int
    clock: datetime
    cash: str
    equity: str
    realized_pnl: str
    unrealized_pnl: str
    visible_quotes: dict[str, str]
    visible_news: list[dict]
    holdings: dict[str, int]


def _compute_replay_response(db: Session, session: ReplaySession) -> ReplayStateResponse:
    scenario = REPLAY_SCENARIOS[session.scenario_id]
    steps = scenario["steps"]
    idx = min(session.step_index, len(steps) - 1)
    current_step = steps[idx]
    current_quotes: dict[str, str] = current_step["quotes"]

    # Strictly reveal ONLY news at or before replay clock (zero future leakage — FR-29, T-08)
    visible_news: list[dict] = []
    for s in steps[: idx + 1]:
        for item in s["news"]:
            visible_news.append({**item, "published_at": s["as_of"]})

    portfolio = db.query(Portfolio).filter(Portfolio.id == session.portfolio_id).first()
    assert portfolio is not None
    positions = db.query(Position).filter(Position.portfolio_id == portfolio.id).all()
    inst_map = {i.id: i.symbol for i in db.query(Instrument).all()}

    mv = Decimal("0.0000")
    upnl = Decimal("0.0000")
    rpnl = Decimal("0.0000")
    holdings_map: dict[str, int] = {}

    for pos in positions:
        rpnl += Decimal(pos.realized_pnl)
        if pos.quantity <= 0:
            continue
        sym = inst_map.get(pos.instrument_id, "")
        holdings_map[sym] = pos.quantity
        price = Decimal(current_quotes.get(sym, "0"))
        mv += _q4(Decimal(pos.quantity) * price)
        upnl += _q4(Decimal(pos.quantity) * (price - Decimal(pos.avg_cost)))

    cash = _q4(Decimal(portfolio.cash))
    equity = _q4(cash + mv)

    return ReplayStateResponse(
        replay_id=session.id,
        scenario_id=session.scenario_id,
        state=session.state,
        step_index=idx,
        total_steps=len(steps),
        clock=session.clock if session.clock.tzinfo else session.clock.replace(tzinfo=timezone.utc),
        cash=f"{cash:.4f}",
        equity=f"{equity:.4f}",
        realized_pnl=f"{_q4(rpnl):.4f}",
        unrealized_pnl=f"{_q4(upnl):.4f}",
        visible_quotes=current_quotes,
        visible_news=visible_news,
        holdings=holdings_map,
    )


def _get_owned_replay(db: Session, replay_id: str, user_id: str) -> ReplaySession:
    rec = db.query(ReplaySession).filter(ReplaySession.id == replay_id).first()
    if rec is None:
        raise ApiError(404, "replay_not_found", "Replay session not found.")
    if rec.user_id != user_id:
        raise ApiError(403, "forbidden", "Access denied to this replay session.")
    return rec


@replay_router.post("", response_model=ReplayStateResponse, status_code=status.HTTP_201_CREATED)
def start_replay(
    payload: ReplayStartRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ReplayStateResponse:
    if payload.scenario_id not in REPLAY_SCENARIOS:
        raise ApiError(404, "scenario_not_found", "Unknown replay scenario.")

    scenario = REPLAY_SCENARIOS[payload.scenario_id]
    first_clock = _parse_utc(scenario["steps"][0]["as_of"])
    cash_val = _q4(payload.starting_cash)

    # Create strictly isolated replay portfolio (SRS §2.4, FR-28, FR-30)
    portfolio = Portfolio(
        user_id=principal.user.id,
        name=f"Replay: {payload.scenario_id}",
        mode="replay",
        starting_cash=cash_val,
        cash=cash_val,
    )
    db.add(portfolio)
    db.flush()

    session = ReplaySession(
        user_id=principal.user.id,
        scenario_id=payload.scenario_id,
        portfolio_id=portfolio.id,
        step_index=0,
        clock=first_clock,
        state="active",
        starting_cash=cash_val,
    )
    db.add(session)
    db.flush()
    portfolio.replay_id = session.id
    db.commit()
    db.refresh(session)
    return _compute_replay_response(db, session)


@replay_router.get("/compare")
def compare_replay_runs(
    run_a: str = Query(...),
    run_b: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    """Illustrative comparison of two replay runs (SRS FR-32: labeled non-causal)."""
    sa = _get_owned_replay(db, run_a, principal.user.id)
    sb = _get_owned_replay(db, run_b, principal.user.id)
    ra = _compute_replay_response(db, sa)
    rb = _compute_replay_response(db, sb)
    return {
        "disclaimer": "Illustrative simulation comparison only; not causal proof of prevented financial losses.",
        "run_a": ra.model_dump(),
        "run_b": rb.model_dump(),
    }


@replay_router.get("/{replay_id}", response_model=ReplayStateResponse)
def get_replay_detail(
    replay_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ReplayStateResponse:
    rec = _get_owned_replay(db, replay_id, principal.user.id)
    return _compute_replay_response(db, rec)


@replay_router.post("/{replay_id}/step", response_model=ReplayStateResponse)
def step_replay(
    replay_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ReplayStateResponse:
    rec = _get_owned_replay(db, replay_id, principal.user.id)
    if rec.state == "finished":
        raise ApiError(409, "replay_finished", "Replay session is already finished.")
    steps = REPLAY_SCENARIOS[rec.scenario_id]["steps"]
    if rec.step_index + 1 >= len(steps):
        rec.state = "finished"
        rec.ended_at = _utcnow()
    else:
        rec.step_index += 1
        rec.clock = _parse_utc(steps[rec.step_index]["as_of"])
    db.commit()
    db.refresh(rec)
    return _compute_replay_response(db, rec)


@replay_router.post("/{replay_id}/trades", response_model=ReplayStateResponse)
def execute_replay_trade(
    replay_id: str,
    payload: ReplayTradeRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ReplayStateResponse:
    rec = _get_owned_replay(db, replay_id, principal.user.id)
    if rec.state != "active":
        raise ApiError(409, "replay_not_active", "Replay session is not active.")

    step = REPLAY_SCENARIOS[rec.scenario_id]["steps"][rec.step_index]
    sym = payload.symbol.upper().strip()
    if sym not in step["quotes"]:
        raise ApiError(404, "unsupported_replay_symbol", f"Symbol {sym} not in replay scenario.")

    inst = db.query(Instrument).filter(Instrument.symbol == sym).first()
    if inst is None:
        inst = Instrument(symbol=sym, name=sym, sector="PSX", exchange="PSX", currency="PKR")
        db.add(inst)
        db.flush()

    price = _q4(Decimal(step["quotes"][sym]))
    gross = _q4(price * Decimal(payload.quantity))
    portfolio = db.query(Portfolio).filter(Portfolio.id == rec.portfolio_id).first()
    assert portfolio is not None

    pos = (
        db.query(Position)
        .filter(Position.portfolio_id == portfolio.id, Position.instrument_id == inst.id)
        .first()
    )

    realized_delta = Decimal("0.0000")
    if payload.side == "BUY":
        if Decimal(portfolio.cash) < gross:
            raise ApiError(409, "insufficient_funds", "Insufficient replay virtual cash.")
        portfolio.cash = _q4(Decimal(portfolio.cash) - gross)
        if pos is None:
            pos = Position(
                portfolio_id=portfolio.id,
                instrument_id=inst.id,
                quantity=payload.quantity,
                avg_cost=price,
                realized_pnl=Decimal("0.0000"),
            )
            db.add(pos)
        else:
            new_qty = pos.quantity + payload.quantity
            new_avg = _q4(((Decimal(pos.quantity) * Decimal(pos.avg_cost)) + gross) / Decimal(new_qty))
            pos.quantity = new_qty
            pos.avg_cost = new_avg
    else:
        if pos is None or pos.quantity < payload.quantity:
            raise ApiError(409, "insufficient_shares", "Insufficient replay shares.")
        realized_delta = _q4((price - Decimal(pos.avg_cost)) * Decimal(payload.quantity))
        pos.quantity -= payload.quantity
        pos.realized_pnl = _q4(Decimal(pos.realized_pnl) + realized_delta)
        if pos.quantity == 0:
            pos.avg_cost = Decimal("0.0000")
        portfolio.cash = _q4(Decimal(portfolio.cash) + gross)

    db.add(
        Trade(
            portfolio_id=portfolio.id,
            instrument_id=inst.id,
            side=payload.side,
            quantity=payload.quantity,
            price=price,
            cash_after=portfolio.cash,
            realized_pnl_delta=realized_delta,
            idem_key=f"replay-{rec.id}-{rec.step_index}-{_utcnow().timestamp()}",
            request_fingerprint=f"{sym}:{payload.side}:{payload.quantity}",
            executed_at=rec.clock,
        )
    )
    db.commit()
    return _compute_replay_response(db, rec)


@replay_router.post("/{replay_id}/finish", response_model=ReplayStateResponse)
def finish_replay(
    replay_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ReplayStateResponse:
    rec = _get_owned_replay(db, replay_id, principal.user.id)
    rec.state = "finished"
    rec.ended_at = _utcnow()
    db.commit()
    db.refresh(rec)
    return _compute_replay_response(db, rec)


@replay_router.post("/{replay_id}/reset", response_model=ReplayStateResponse, status_code=status.HTTP_201_CREATED)
def reset_replay(
    replay_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ReplayStateResponse:
    """Create a fresh replay run ID while preserving prior run results (SRS UC-04)."""
    prior = _get_owned_replay(db, replay_id, principal.user.id)
    return start_replay(
        ReplayStartRequest(scenario_id=prior.scenario_id, starting_cash=Decimal(prior.starting_cash)),
        principal=principal,
        db=db,
    )
