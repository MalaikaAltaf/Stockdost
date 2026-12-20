"""Pydantic contracts for Market & Portfolio APIs (decimals serialized as strings per SRS §10)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class PortfolioCreateRequest(BaseModel):
    name: str = Field(default="My Paper Portfolio", min_length=1, max_length=100)
    mode: str = Field(default="paper", pattern="^(paper|manual)$")
    starting_cash: Decimal = Field(default=Decimal("50000.0000"), ge=Decimal("0"))


class TradeCreateRequest(BaseModel):
    side: str = Field(..., pattern="^(BUY|SELL)$")
    instrument_id: str = Field(..., min_length=1)
    quantity: int = Field(..., gt=0)
    # Manual-tracking mode only (FR-09)
    manual_price: Decimal | None = Field(default=None, gt=Decimal("0"))
    manual_executed_at: datetime | None = None


class TradeResponse(BaseModel):
    trade_id: str
    portfolio_id: str
    instrument_id: str
    symbol: str
    side: str
    quantity: int
    executed_price: str
    cash_after: str | None
    realized_pnl_delta: str
    quote_as_of: datetime | None
    mode: str
    self_reported: bool
    executed_at: datetime


class HoldingSummary(BaseModel):
    instrument_id: str
    symbol: str
    name: str
    sector: str
    quantity: int
    avg_cost: str
    latest_price: str | None
    quote_as_of: datetime | None
    market_value: str | None
    unrealized_pnl: str | None
    realized_pnl: str
    allocation_pct: str | None


class PortfolioSummaryResponse(BaseModel):
    id: str
    name: str
    mode: str
    currency: str = "PKR"
    is_simulation: bool
    starting_cash: str | None
    cash: str | None
    market_value: str | None
    equity: str | None
    realized_pnl: str
    unrealized_pnl: str | None
    completeness: str
    holdings: list[HoldingSummary]


class SnapshotResponse(BaseModel):
    id: str
    as_of: datetime
    cash: str
    market_value: str
    equity: str
    realized_pnl: str
    unrealized_pnl: str
    completeness: str
