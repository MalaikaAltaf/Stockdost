"""Attributed financial news models & deduplicated importer (SRS FR-13, T-04)."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.core.database import Base
from app.modules.behavior_ml.sentiment import FinancialSentimentAnalyzer
from app.modules.market.models import Dataset, Instrument

DEFAULT_NEWS_FIXTURE = Path(__file__).resolve().parents[3] / "fixtures" / "psx_news_v1.json"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


def _parse_iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class NewsEvent(Base):
    __tablename__ = "news_events"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_news_source_external_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    major_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sentiment_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class NewsInstrument(Base):
    __tablename__ = "news_instruments"
    __table_args__ = (UniqueConstraint("news_id", "instrument_id", name="uq_news_instrument"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    news_id: Mapped[str] = mapped_column(ForeignKey("news_events.id", ondelete="CASCADE"), index=True, nullable=False)
    instrument_id: Mapped[str] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), index=True, nullable=False
    )


@dataclass(frozen=True)
class NewsImportSummary:
    inserted: int
    skipped_duplicate: int
    ignored_future_dated: int


def import_news_payload(
    db: Session,
    payload: dict,
    *,
    now_override: datetime | None = None,
) -> NewsImportSummary:
    now = now_override or _utcnow()
    version = str(payload.get("dataset_version", "psx_news_v1.0"))
    dataset = db.query(Dataset).filter(Dataset.version == version).first()
    if dataset is None:
        dataset = Dataset(version=version, mode=str(payload.get("mode", "fixture")), provenance="curated news fixture")
        db.add(dataset)
        db.flush()

    instruments_by_sym = {i.symbol: i for i in db.query(Instrument).all()}
    analyzer = FinancialSentimentAnalyzer(use_finbert=False)

    inserted = 0
    skipped = 0
    ignored_future = 0

    for item in payload.get("news", []):
        pub_at = _parse_iso_utc(str(item["published_at"]))
        # SRS FR-13 & T-04: strictly ignore future-dated news items
        if pub_at > now:
            ignored_future += 1
            continue

        source = str(item["source"]).strip()
        ext_id = str(item["external_id"]).strip()
        exists = (
            db.query(NewsEvent)
            .filter(NewsEvent.source == source, NewsEvent.external_id == ext_id)
            .first()
        )
        if exists is not None:
            skipped += 1
            continue

        title = str(item["title"]).strip()
        summary = str(item.get("summary", "")).strip()
        sent = analyzer.score_text(f"{title}. {summary}")

        news = NewsEvent(
            external_id=ext_id,
            dataset_id=dataset.id,
            source=source,
            published_at=pub_at,
            title=title,
            summary=summary,
            source_url=str(item.get("source_url", "")).strip(),
            major_flag=bool(item.get("major_flag", False)),
            sentiment_score=sent.score,
        )
        db.add(news)
        db.flush()

        for sym in item.get("symbols", []):
            inst = instruments_by_sym.get(str(sym).upper().strip())
            if inst is not None:
                db.add(NewsInstrument(news_id=news.id, instrument_id=inst.id))

        inserted += 1

    db.commit()
    return NewsImportSummary(
        inserted=inserted,
        skipped_duplicate=skipped,
        ignored_future_dated=ignored_future,
    )


def import_news_file(db: Session, path: Path | None = None, *, now_override: datetime | None = None) -> NewsImportSummary:
    p = path or DEFAULT_NEWS_FIXTURE
    return import_news_payload(db, json.loads(p.read_text(encoding="utf-8")), now_override=now_override)
