"""Idempotent PSX fixture importer with malformed-row quarantine (SRS FR-10)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy.orm import Session

from .models import Dataset, Instrument, QuarantinedQuoteRow, Quote

DEFAULT_FIXTURE_PATH = Path(__file__).resolve().parents[3] / "fixtures" / "psx_fixtures_v1.json"


@dataclass(frozen=True)
class FixtureImportSummary:
    dataset_id: str
    dataset_version: str
    instruments_upserted: int
    quotes_inserted: int
    quotes_skipped_duplicate: int
    rows_quarantined: int


def _parse_iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def import_fixture_file(db: Session, fixture_path: Path | None = None) -> FixtureImportSummary:
    path = fixture_path or DEFAULT_FIXTURE_PATH
    payload = json.loads(path.read_text(encoding="utf-8"))
    return import_fixture_payload(db, payload)


def import_fixture_payload(db: Session, payload: dict) -> FixtureImportSummary:
    version = str(payload["dataset_version"]).strip()
    mode = str(payload.get("mode", "fixture")).strip()
    provenance = str(payload.get("provenance", "unknown")).strip()
    currency = str(payload.get("currency", "PKR")).strip()

    dataset = db.query(Dataset).filter(Dataset.version == version).first()
    if dataset is None:
        dataset = Dataset(version=version, mode=mode, provenance=provenance)
        db.add(dataset)
        db.flush()

    instruments_by_symbol: dict[str, Instrument] = {
        inst.symbol: inst for inst in db.query(Instrument).all()
    }
    upserted = 0
    for item in payload.get("instruments", []):
        sym = str(item["symbol"]).upper().strip()
        if sym not in instruments_by_symbol:
            inst = Instrument(
                symbol=sym,
                name=str(item["name"]).strip(),
                sector=str(item.get("sector", "General")).strip(),
                exchange=str(item.get("exchange", "PSX")).strip(),
                currency=currency,
            )
            db.add(inst)
            db.flush()
            instruments_by_symbol[sym] = inst
            upserted += 1

    inserted = 0
    skipped = 0
    quarantined = 0

    for row in payload.get("quotes", []):
        try:
            sym = str(row.get("symbol", "")).upper().strip()
            if sym not in instruments_by_symbol:
                raise ValueError(f"Unsupported symbol: {sym}")

            price = Decimal(str(row.get("price", ""))).quantize(Decimal("0.0001"))
            if price <= Decimal("0"):
                raise ValueError(f"Non-positive price: {price}")

            as_of = _parse_iso_utc(str(row.get("as_of", "")))
            source = str(row.get("source", version)).strip()
            if not source:
                raise ValueError("Missing quote source")

            inst = instruments_by_symbol[sym]
            exists = (
                db.query(Quote)
                .filter(
                    Quote.source == source,
                    Quote.instrument_id == inst.id,
                    Quote.dataset_id == dataset.id,
                    Quote.as_of == as_of,
                )
                .first()
            )
            if exists is not None:
                skipped += 1
                continue

            db.add(
                Quote(
                    instrument_id=inst.id,
                    dataset_id=dataset.id,
                    source=source,
                    mode=mode,
                    as_of=as_of,
                    price=price,
                )
            )
            inserted += 1
        except (ValueError, InvalidOperation, KeyError) as exc:
            db.add(
                QuarantinedQuoteRow(
                    dataset_version=version,
                    raw_payload=json.dumps(row),
                    reason=str(exc),
                )
            )
            quarantined += 1

    db.commit()
    return FixtureImportSummary(
        dataset_id=dataset.id,
        dataset_version=version,
        instruments_upserted=upserted,
        quotes_inserted=inserted,
        quotes_skipped_duplicate=skipped,
        rows_quarantined=quarantined,
    )
