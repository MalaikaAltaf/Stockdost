"""SQLAlchemy ORM model & versioned PSX crash/recovery scenario for Replay (SRS §6.1, §9)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class ReplaySession(Base):
    __tablename__ = "replay_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    scenario_id: Mapped[str] = mapped_column(String(64), default="psx_crash_rally_v1", nullable=False)
    portfolio_id: Mapped[str] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), unique=True, nullable=False)
    step_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    clock: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(String(24), default="active", nullable=False)  # active | paused | finished
    starting_cash: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=Decimal("50000.0000"), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# Deterministic versioned PSX crash-and-recovery replay timeline (6 steps)
REPLAY_SCENARIOS: dict[str, dict] = {
    "psx_crash_rally_v1": {
        "title": "PSX Macro Volatility & Recovery (Simulated Scenario v1)",
        "mode": "replay_fixture",
        "steps": [
            {
                "as_of": "2025-03-01T09:00:00Z",
                "quotes": {"HBL": "150.0000", "OGDC": "200.0000", "ENGRO": "310.0000"},
                "news": [
                    {"id": "rep-n1", "title": "PSX opens steady ahead of quarterly earnings", "major": False}
                ],
            },
            {
                "as_of": "2025-03-02T09:00:00Z",
                "quotes": {"HBL": "144.0000", "OGDC": "190.0000", "ENGRO": "302.0000"},
                "news": [
                    {"id": "rep-n2", "title": "Global crude dip weighs on energy & banking stocks", "major": False}
                ],
            },
            {
                "as_of": "2025-03-03T09:00:00Z",
                "quotes": {"HBL": "136.5000", "OGDC": "178.0000", "ENGRO": "288.0000"},
                "news": [
                    {"id": "rep-n3", "title": "Sharp broad-market selloff triggers 6% drawdown across KSE-100", "major": True}
                ],
            },
            {
                "as_of": "2025-03-04T09:00:00Z",
                "quotes": {"HBL": "141.0000", "OGDC": "185.0000", "ENGRO": "296.0000"},
                "news": [
                    {"id": "rep-n4", "title": "Value buyers return as SBP reaffirms macro stability", "major": False}
                ],
            },
            {
                "as_of": "2025-03-05T09:00:00Z",
                "quotes": {"HBL": "149.5000", "OGDC": "198.0000", "ENGRO": "309.0000"},
                "news": [
                    {"id": "rep-n5", "title": "Banking and fertilizer sectors recover prior week losses", "major": False}
                ],
            },
            {
                "as_of": "2025-03-06T09:00:00Z",
                "quotes": {"HBL": "156.0000", "OGDC": "208.0000", "ENGRO": "320.0000"},
                "news": [
                    {"id": "rep-n6", "title": "KSE-100 closes above pre-drop levels on strong earnings", "major": False}
                ],
            },
        ],
    }
}
