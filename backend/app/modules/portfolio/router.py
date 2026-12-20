"""Owner-scoped Portfolio, Trade Execution, and Valuation Snapshot routes (SRS §10)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.auth.deps import AuthenticatedPrincipal, get_current_principal
from app.modules.market.models import Instrument
from .models import Portfolio, PortfolioSnapshot, Trade
from .schemas import (
    PortfolioCreateRequest,
    PortfolioSummaryResponse,
    SnapshotResponse,
    TradeCreateRequest,
    TradeResponse,
)
from .service import compute_portfolio_summary, create_portfolio, execute_trade

portfolio_router = APIRouter(prefix="/portfolios", tags=["portfolio"])


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _get_owned_portfolio(db: Session, portfolio_id: str, user_id: str) -> Portfolio:
    portfolio = db.query(Portfolio).filter(Portfolio.id == portfolio_id).first()
    if portfolio is None:
        raise ApiError(404, "portfolio_not_found", "Portfolio not found.")
    if portfolio.user_id != user_id:
        raise ApiError(403, "forbidden", "You do not have access to this portfolio.")
    return portfolio


@portfolio_router.get("", response_model=list[PortfolioSummaryResponse])
def list_portfolios(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[PortfolioSummaryResponse]:
    rows = (
        db.query(Portfolio)
        .filter(Portfolio.user_id == principal.user.id, Portfolio.mode != "replay")
        .order_by(Portfolio.created_at.asc())
        .all()
    )
    return [compute_portfolio_summary(db, p) for p in rows]


@portfolio_router.post("", response_model=PortfolioSummaryResponse, status_code=status.HTTP_201_CREATED)
def create_user_portfolio(
    payload: PortfolioCreateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PortfolioSummaryResponse:
    portfolio = create_portfolio(
        db,
        user_id=principal.user.id,
        name=payload.name,
        mode=payload.mode,
        starting_cash=payload.starting_cash,
    )
    return compute_portfolio_summary(db, portfolio)


@portfolio_router.get("/{portfolio_id}", response_model=PortfolioSummaryResponse)
def get_portfolio_detail(
    portfolio_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> PortfolioSummaryResponse:
    portfolio = _get_owned_portfolio(db, portfolio_id, principal.user.id)
    return compute_portfolio_summary(db, portfolio)


@portfolio_router.post("/{portfolio_id}/trades", response_model=TradeResponse)
def submit_trade(
    portfolio_id: str,
    payload: TradeCreateRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> TradeResponse:
    if not idempotency_key or not idempotency_key.strip():
        raise ApiError(400, "missing_idempotency_key", "Idempotency-Key header is required.")

    portfolio = _get_owned_portfolio(db, portfolio_id, principal.user.id)
    trade_resp, is_replay = execute_trade(
        db,
        portfolio=portfolio,
        req=payload,
        idem_key=idempotency_key.strip(),
    )
    response.status_code = status.HTTP_200_OK if is_replay else status.HTTP_201_CREATED
    return trade_resp


@portfolio_router.get("/{portfolio_id}/trades", response_model=list[TradeResponse])
def list_portfolio_trades(
    portfolio_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[TradeResponse]:
    portfolio = _get_owned_portfolio(db, portfolio_id, principal.user.id)
    trades = (
        db.query(Trade)
        .filter(Trade.portfolio_id == portfolio.id)
        .order_by(Trade.executed_at.desc())
        .limit(limit)
        .all()
    )
    inst_ids = {t.instrument_id for t in trades}
    inst_map = (
        {i.id: i.symbol for i in db.query(Instrument).filter(Instrument.id.in_(inst_ids)).all()}
        if inst_ids
        else {}
    )
    return [
        TradeResponse(
            trade_id=t.id,
            portfolio_id=t.portfolio_id,
            instrument_id=t.instrument_id,
            symbol=inst_map.get(t.instrument_id, ""),
            side=t.side,
            quantity=t.quantity,
            executed_price=f"{Decimal(t.price):.4f}",
            cash_after=f"{Decimal(t.cash_after):.4f}" if t.cash_after is not None else None,
            realized_pnl_delta=f"{Decimal(t.realized_pnl_delta):.4f}",
            quote_as_of=_as_utc(t.quote_as_of) if t.quote_as_of else None,
            mode=portfolio.mode,
            self_reported=t.self_reported,
            executed_at=_as_utc(t.executed_at),
        )
        for t in trades
    ]


@portfolio_router.get("/{portfolio_id}/snapshots", response_model=list[SnapshotResponse])
def list_portfolio_snapshots(
    portfolio_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[SnapshotResponse]:
    portfolio = _get_owned_portfolio(db, portfolio_id, principal.user.id)
    snaps = (
        db.query(PortfolioSnapshot)
        .filter(PortfolioSnapshot.portfolio_id == portfolio.id)
        .order_by(PortfolioSnapshot.as_of.asc())
        .limit(limit)
        .all()
    )
    return [
        SnapshotResponse(
            id=s.id,
            as_of=_as_utc(s.as_of),
            cash=f"{Decimal(s.cash):.4f}",
            market_value=f"{Decimal(s.market_value):.4f}",
            equity=f"{Decimal(s.equity):.4f}",
            realized_pnl=f"{Decimal(s.realized_pnl):.4f}",
            unrealized_pnl=f"{Decimal(s.unrealized_pnl):.4f}",
            completeness=s.completeness,
        )
        for s in snaps
    ]
