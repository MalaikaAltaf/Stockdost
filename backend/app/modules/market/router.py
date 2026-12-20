"""Market instrument explorer & quote history routes (SRS §10)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.auth.deps import AuthenticatedPrincipal, get_current_principal
from .models import Instrument, Quote

market_router = APIRouter(prefix="/instruments", tags=["market"])


class InstrumentItem(BaseModel):
    id: str
    symbol: str
    name: str
    sector: str
    exchange: str
    currency: str
    latest_price: str | None
    previous_price: str | None
    change_pct: str | None
    quote_as_of: datetime | None
    source: str | None
    mode: str | None


class QuoteItem(BaseModel):
    id: str
    price: str
    as_of: datetime
    source: str
    mode: str


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@market_router.get("", response_model=list[InstrumentItem])
def list_instruments(
    q: str | None = Query(default=None, max_length=64),
    sector: str | None = Query(default=None, max_length=64),
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[InstrumentItem]:
    query = db.query(Instrument)
    if sector and sector.lower() != "all":
        query = query.filter(Instrument.sector.ilike(sector))
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(Instrument.symbol.ilike(pattern) | Instrument.name.ilike(pattern))

    instruments = query.order_by(Instrument.symbol.asc()).all()
    results: list[InstrumentItem] = []

    for inst in instruments:
        recent_quotes = (
            db.query(Quote)
            .filter(Quote.instrument_id == inst.id)
            .order_by(Quote.as_of.desc(), Quote.created_at.desc())
            .limit(2)
            .all()
        )
        latest = recent_quotes[0] if recent_quotes else None
        prev = recent_quotes[1] if len(recent_quotes) > 1 else None
        change_pct: str | None = None
        if latest is not None and prev is not None and Decimal(prev.price) > 0:
            pct = ((Decimal(latest.price) - Decimal(prev.price)) / Decimal(prev.price)) * Decimal("100")
            change_pct = f"{pct:.2f}"

        results.append(
            InstrumentItem(
                id=inst.id,
                symbol=inst.symbol,
                name=inst.name,
                sector=inst.sector,
                exchange=inst.exchange,
                currency=inst.currency,
                latest_price=f"{Decimal(latest.price):.4f}" if latest else None,
                previous_price=f"{Decimal(prev.price):.4f}" if prev else None,
                change_pct=change_pct,
                quote_as_of=_as_utc(latest.as_of) if latest else None,
                source=latest.source if latest else None,
                mode=latest.mode if latest else None,
            )
        )
    return results


@market_router.get("/{instrument_id}/quotes", response_model=list[QuoteItem])
def get_instrument_quotes(
    instrument_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[QuoteItem]:
    inst = db.query(Instrument).filter(Instrument.id == instrument_id).first()
    if inst is None:
        raise ApiError(404, "instrument_not_found", "Instrument not found.")

    rows = (
        db.query(Quote)
        .filter(Quote.instrument_id == inst.id)
        .order_by(Quote.as_of.desc())
        .limit(limit)
        .all()
    )
    return [
        QuoteItem(
            id=r.id,
            price=f"{Decimal(r.price):.4f}",
            as_of=_as_utc(r.as_of),
            source=r.source,
            mode=r.mode,
        )
        for r in rows
    ]
