"""Atomic financial calculations, idempotent trade execution, and valuation (SRS §7.2, FR-05..09)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.market.models import Instrument, Quote
from .models import CashLedgerEntry, Portfolio, PortfolioSnapshot, Position, Trade
from .schemas import HoldingSummary, PortfolioSummaryResponse, TradeCreateRequest, TradeResponse

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")


def _q4(val: Decimal) -> Decimal:
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


def _fmt(val: Decimal) -> str:
    return f"{_q4(val):.4f}"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _fingerprint(req: TradeCreateRequest) -> str:
    canonical = json.dumps(
        {
            "side": req.side,
            "instrument_id": req.instrument_id,
            "quantity": req.quantity,
            "manual_price": str(req.manual_price) if req.manual_price is not None else None,
            "manual_executed_at": (
                req.manual_executed_at.isoformat() if req.manual_executed_at is not None else None
            ),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def get_latest_quote(db: Session, instrument_id: str) -> Quote | None:
    return (
        db.query(Quote)
        .filter(Quote.instrument_id == instrument_id)
        .order_by(Quote.as_of.desc(), Quote.created_at.desc())
        .first()
    )


def create_portfolio(
    db: Session,
    *,
    user_id: str,
    name: str,
    mode: str,
    starting_cash: Decimal,
) -> Portfolio:
    cash_val = _q4(starting_cash) if mode == "paper" else Decimal("0.0000")
    portfolio = Portfolio(
        user_id=user_id,
        name=name.strip(),
        mode=mode,
        starting_cash=cash_val,
        cash=cash_val,
    )
    db.add(portfolio)
    db.flush()

    if mode == "paper" and cash_val > Decimal("0"):
        db.add(
            CashLedgerEntry(
                portfolio_id=portfolio.id,
                amount=cash_val,
                entry_type="initial_funding",
            )
        )
    db.commit()
    db.refresh(portfolio)
    return portfolio


def compute_portfolio_summary(db: Session, portfolio: Portfolio) -> PortfolioSummaryResponse:
    positions = db.query(Position).filter(Position.portfolio_id == portfolio.id).all()
    instrument_ids = [p.instrument_id for p in positions]
    instruments = (
        {i.id: i for i in db.query(Instrument).filter(Instrument.id.in_(instrument_ids)).all()}
        if instrument_ids
        else {}
    )

    total_realized = Decimal("0.0000")
    total_market_value = Decimal("0.0000")
    total_unrealized = Decimal("0.0000")
    any_missing_quote = False

    holding_rows: list[tuple[Position, Instrument, Quote | None, Decimal | None, Decimal | None]] = []

    for pos in positions:
        total_realized += Decimal(pos.realized_pnl)
        if pos.quantity <= 0:
            continue
        inst = instruments[pos.instrument_id]
        quote = get_latest_quote(db, pos.instrument_id)
        if quote is None:
            any_missing_quote = True
            holding_rows.append((pos, inst, None, None, None))
        else:
            qty = Decimal(pos.quantity)
            price = Decimal(quote.price)
            avg_cost = Decimal(pos.avg_cost)
            mv = _q4(qty * price)
            upnl = _q4(qty * (price - avg_cost))
            total_market_value += mv
            total_unrealized += upnl
            holding_rows.append((pos, inst, quote, mv, upnl))

    is_manual = portfolio.mode == "manual"
    completeness = "partial" if any_missing_quote else "complete"

    if is_manual:
        equity = None if any_missing_quote else _q4(total_market_value)
    else:
        equity = None if any_missing_quote else _q4(Decimal(portfolio.cash) + total_market_value)

    holdings: list[HoldingSummary] = []
    denom = equity if (equity is not None and equity > Decimal("0")) else None

    for pos, inst, quote, mv, upnl in holding_rows:
        alloc = (
            f"{((mv / denom) * Decimal('100')).quantize(Q2, rounding=ROUND_HALF_UP):.2f}"
            if (mv is not None and denom is not None)
            else None
        )
        holdings.append(
            HoldingSummary(
                instrument_id=inst.id,
                symbol=inst.symbol,
                name=inst.name,
                sector=inst.sector,
                quantity=pos.quantity,
                avg_cost=_fmt(Decimal(pos.avg_cost)),
                latest_price=_fmt(Decimal(quote.price)) if quote is not None else None,
                quote_as_of=_as_utc(quote.as_of) if quote is not None else None,
                market_value=_fmt(mv) if mv is not None else None,
                unrealized_pnl=_fmt(upnl) if upnl is not None else None,
                realized_pnl=_fmt(Decimal(pos.realized_pnl)),
                allocation_pct=alloc,
            )
        )

    return PortfolioSummaryResponse(
        id=portfolio.id,
        name=portfolio.name,
        mode=portfolio.mode,
        is_simulation=(portfolio.mode in {"paper", "replay"}),
        starting_cash=None if is_manual else _fmt(Decimal(portfolio.starting_cash)),
        cash=None if is_manual else _fmt(Decimal(portfolio.cash)),
        market_value=None if any_missing_quote else _fmt(total_market_value),
        equity=None if equity is None else _fmt(equity),
        realized_pnl=_fmt(total_realized),
        unrealized_pnl=None if any_missing_quote else _fmt(total_unrealized),
        completeness=completeness,
        holdings=holdings,
    )


def execute_trade(
    db: Session,
    *,
    portfolio: Portfolio,
    req: TradeCreateRequest,
    idem_key: str,
    max_quote_age_hours: int | None = None,
    now_override: datetime | None = None,
) -> tuple[TradeResponse, bool]:
    """Execute paper or manual trade atomically with idempotency & concurrency safety.

    Returns (TradeResponse, is_idempotent_replay).
    """
    now = now_override or _utcnow()
    req_fp = _fingerprint(req)

    # 1. Check idempotency key first
    existing_trade = (
        db.query(Trade)
        .filter(Trade.portfolio_id == portfolio.id, Trade.idem_key == idem_key)
        .first()
    )
    if existing_trade is not None:
        if existing_trade.request_fingerprint != req_fp:
            raise ApiError(
                409,
                "idempotency_conflict",
                "Idempotency-Key was already used with a different request payload.",
            )
        inst = db.query(Instrument).filter(Instrument.id == existing_trade.instrument_id).first()
        return (
            TradeResponse(
                trade_id=existing_trade.id,
                portfolio_id=existing_trade.portfolio_id,
                instrument_id=existing_trade.instrument_id,
                symbol=inst.symbol if inst else "",
                side=existing_trade.side,
                quantity=existing_trade.quantity,
                executed_price=_fmt(Decimal(existing_trade.price)),
                cash_after=(
                    _fmt(Decimal(existing_trade.cash_after))
                    if existing_trade.cash_after is not None
                    else None
                ),
                realized_pnl_delta=_fmt(Decimal(existing_trade.realized_pnl_delta)),
                quote_as_of=_as_utc(existing_trade.quote_as_of) if existing_trade.quote_as_of else None,
                mode=portfolio.mode,
                self_reported=existing_trade.self_reported,
                executed_at=_as_utc(existing_trade.executed_at),
            ),
            True,
        )

    # 2. Validate instrument
    inst = db.query(Instrument).filter(Instrument.id == req.instrument_id).first()
    if inst is None:
        raise ApiError(404, "unsupported_instrument", "Instrument not found or unsupported.")

    is_manual = portfolio.mode == "manual"
    quote: Quote | None = None

    if is_manual:
        if req.manual_price is None:
            raise ApiError(422, "manual_price_required", "manual_price is required for manual tracking mode.")
        exec_price = _q4(req.manual_price)
        exec_time = _as_utc(req.manual_executed_at) if req.manual_executed_at else now
        quote_as_of = None
    else:
        if req.manual_price is not None:
            raise ApiError(422, "manual_price_not_allowed", "Paper trades execute at latest eligible quote only.")
        quote = get_latest_quote(db, inst.id)
        if quote is None:
            raise ApiError(409, "missing_quote", "No eligible market quote available for this instrument.")
        quote_as_of = _as_utc(quote.as_of)
        if max_quote_age_hours is not None and (now - quote_as_of) > timedelta(hours=max_quote_age_hours):
            raise ApiError(409, "stale_quote", "Latest market quote is stale; trade execution blocked.")
        exec_price = _q4(Decimal(quote.price))
        exec_time = now

    qty_dec = Decimal(req.quantity)
    gross_amount = _q4(qty_dec * exec_price)
    realized_delta = Decimal("0.0000")
    cash_after: Decimal | None = None

    # 3. Atomic cash & position mutation (concurrency-safe conditional UPDATE for BUY/SELL)
    try:
        pos = (
            db.query(Position)
            .filter(Position.portfolio_id == portfolio.id, Position.instrument_id == inst.id)
            .with_for_update()
            .first()
        )

        if req.side == "BUY":
            if not is_manual:
                # Atomic conditional debit prevents concurrent overspend (SRS T-03)
                res = db.execute(
                    update(Portfolio)
                    .where(Portfolio.id == portfolio.id, Portfolio.cash >= gross_amount)
                    .values(cash=Portfolio.cash - gross_amount)
                )
                if res.rowcount == 0:
                    db.rollback()
                    raise ApiError(409, "insufficient_funds", "Insufficient paper cash balance for this buy order.")
                db.refresh(portfolio)
                cash_after = _q4(Decimal(portfolio.cash))

            if pos is None:
                pos = Position(
                    portfolio_id=portfolio.id,
                    instrument_id=inst.id,
                    quantity=req.quantity,
                    avg_cost=exec_price,
                    realized_pnl=Decimal("0.0000"),
                )
                db.add(pos)
            else:
                old_qty = Decimal(pos.quantity)
                old_avg = Decimal(pos.avg_cost)
                new_qty = pos.quantity + req.quantity
                new_avg = _q4(((old_qty * old_avg) + (qty_dec * exec_price)) / Decimal(new_qty))
                pos.quantity = new_qty
                pos.avg_cost = new_avg
        else:
            # SELL
            if pos is None or pos.quantity < req.quantity:
                db.rollback()
                raise ApiError(409, "insufficient_shares", "Insufficient shares held for this sell order.")

            avg_cost = Decimal(pos.avg_cost)
            realized_delta = _q4((exec_price - avg_cost) * qty_dec)
            pos.quantity = pos.quantity - req.quantity
            pos.realized_pnl = _q4(Decimal(pos.realized_pnl) + realized_delta)
            if pos.quantity == 0:
                pos.avg_cost = Decimal("0.0000")

            if not is_manual:
                db.execute(
                    update(Portfolio)
                    .where(Portfolio.id == portfolio.id)
                    .values(cash=Portfolio.cash + gross_amount)
                )
                db.refresh(portfolio)
                cash_after = _q4(Decimal(portfolio.cash))

        trade = Trade(
            portfolio_id=portfolio.id,
            instrument_id=inst.id,
            side=req.side,
            quantity=req.quantity,
            price=exec_price,
            quote_id=quote.id if quote is not None else None,
            quote_as_of=quote_as_of,
            cash_after=cash_after,
            realized_pnl_delta=realized_delta,
            self_reported=is_manual,
            idem_key=idem_key,
            request_fingerprint=req_fp,
            executed_at=exec_time,
        )
        db.add(trade)
        db.flush()

        if not is_manual:
            db.add(
                CashLedgerEntry(
                    portfolio_id=portfolio.id,
                    trade_id=trade.id,
                    amount=-gross_amount if req.side == "BUY" else gross_amount,
                    entry_type="buy_debit" if req.side == "BUY" else "sell_credit",
                )
            )

            # Record updated valuation snapshot
            summary = compute_portfolio_summary(db, portfolio)
            if summary.market_value is not None and summary.equity is not None and summary.unrealized_pnl is not None:
                db.add(
                    PortfolioSnapshot(
                        portfolio_id=portfolio.id,
                        as_of=exec_time,
                        cash=_q4(Decimal(portfolio.cash)),
                        market_value=Decimal(summary.market_value),
                        equity=Decimal(summary.equity),
                        realized_pnl=Decimal(summary.realized_pnl),
                        unrealized_pnl=Decimal(summary.unrealized_pnl),
                        completeness=summary.completeness,
                    )
                )

        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # Race on identical Idempotency-Key -> re-read committed trade
        raced = (
            db.query(Trade)
            .filter(Trade.portfolio_id == portfolio.id, Trade.idem_key == idem_key)
            .first()
        )
        if raced is not None and raced.request_fingerprint == req_fp:
            return (
                TradeResponse(
                    trade_id=raced.id,
                    portfolio_id=raced.portfolio_id,
                    instrument_id=raced.instrument_id,
                    symbol=inst.symbol,
                    side=raced.side,
                    quantity=raced.quantity,
                    executed_price=_fmt(Decimal(raced.price)),
                    cash_after=_fmt(Decimal(raced.cash_after)) if raced.cash_after is not None else None,
                    realized_pnl_delta=_fmt(Decimal(raced.realized_pnl_delta)),
                    quote_as_of=_as_utc(raced.quote_as_of) if raced.quote_as_of else None,
                    mode=portfolio.mode,
                    self_reported=raced.self_reported,
                    executed_at=_as_utc(raced.executed_at),
                ),
                True,
            )
        raise ApiError(409, "trade_conflict", "Concurrent trade conflict; please retry.") from exc

    return (
        TradeResponse(
            trade_id=trade.id,
            portfolio_id=trade.portfolio_id,
            instrument_id=trade.instrument_id,
            symbol=inst.symbol,
            side=trade.side,
            quantity=trade.quantity,
            executed_price=_fmt(Decimal(trade.price)),
            cash_after=_fmt(cash_after) if cash_after is not None else None,
            realized_pnl_delta=_fmt(realized_delta),
            quote_as_of=quote_as_of,
            mode=portfolio.mode,
            self_reported=is_manual,
            executed_at=exec_time,
        ),
        False,
    )
