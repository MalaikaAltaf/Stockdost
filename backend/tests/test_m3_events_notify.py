"""SRS T-04 & T-06 Acceptance Tests: News Dedupe, Out-of-Order Quotes, Quiet Hours, FCM Outage, WS."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import create_app
from app.modules.auth.models import Device
from app.modules.market.fixture_importer import import_fixture_file, import_fixture_payload
from app.modules.market.models import Instrument
from app.modules.market.news import import_news_payload
from app.modules.notify.service import run_daily_checkins
from app.modules.portfolio.service import get_latest_quote


@pytest.fixture()
def env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=engine)
    app = create_app()

    def _override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app), TestingSessionLocal


def _register(client: TestClient, email: str) -> tuple[str, dict[str, str]]:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "display_name": "Investor"},
    )
    tok = r.json()["access_token"]
    return tok, {"Authorization": f"Bearer {tok}"}


def test_t04_out_of_order_quotes_and_future_news_filtering(env) -> None:
    """SRS T-04: Out-of-order quotes never overwrite newer snapshot; future-dated & duplicate news ignored."""
    client, SessionLocal = env
    _, headers = _register(client, "t04@stockdost.pk")

    db = SessionLocal()
    import_fixture_file(db)
    # Import an OLDER quote after newer quote already exists
    import_fixture_payload(
        db,
        {
            "dataset_version": "psx_older_v0",
            "mode": "fixture",
            "provenance": "out-of-order test",
            "instruments": [{"symbol": "HBL", "name": "Habib Bank Ltd.", "sector": "Banks"}],
            "quotes": [
                {"symbol": "HBL", "price": "110.0000", "as_of": "2026-12-10T10:00:00Z", "source": "late_arrival"}
            ],
        },
    )
    hbl = db.query(Instrument).filter(Instrument.symbol == "HBL").first()
    latest = get_latest_quote(db, hbl.id)
    assert latest is not None and Decimal(latest.price) == Decimal("152.5000")

    # News deduplication + future-dated rejection
    now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    res = import_news_payload(
        db,
        {
            "dataset_version": "news_t04",
            "news": [
                {
                    "external_id": "n-1",
                    "source": "Dawn",
                    "published_at": "2026-12-18T11:00:00Z",
                    "title": "HBL profit surge",
                    "symbols": ["HBL"],
                },
                {
                    "external_id": "n-1",
                    "source": "Dawn",
                    "published_at": "2026-12-18T11:00:00Z",
                    "title": "HBL profit surge duplicate",
                    "symbols": ["HBL"],
                },
                {
                    "external_id": "n-future",
                    "source": "Dawn",
                    "published_at": (now + timedelta(days=2)).isoformat(),
                    "title": "Future news must be ignored",
                    "symbols": ["HBL"],
                },
            ],
        },
        now_override=now,
    )
    assert res.inserted == 1
    assert res.skipped_duplicate == 1
    assert res.ignored_future_dated == 1
    db.close()

    news_resp = client.get("/api/v1/news?symbol=HBL", headers=headers)
    assert news_resp.status_code == 200
    assert len(news_resp.json()) == 1
    assert news_resp.json()[0]["sentiment_score"] > 0


def test_t06_checkin_dedupe_quiet_hours_fcm_outage_and_ws_auth(env) -> None:
    """SRS T-06: Duplicate scheduled task -> 1 inbox item; opted-out user -> 0; FCM outage -> inbox accessible; WS auth."""
    client, SessionLocal = env
    token_opted_in, h_in = _register(client, "in@stockdost.pk")
    _, h_out = _register(client, "out@stockdost.pk")

    # Enable alerts on user 1, leave user 2 opted out
    client.patch("/api/v1/me/profile", json={"alerts_consent": True}, headers=h_in)
    # Register a device whose token will fail/be revoked during FCM send
    client.post("/api/v1/devices", json={"fcm_token": "fcm-revoked-token-123", "platform": "android"}, headers=h_in)

    db = SessionLocal()
    # 1. Quiet hours check (23:30 Asia/Karachi = 18:30 UTC) -> skipped!
    quiet_utc = datetime(2026, 12, 18, 18, 30, tzinfo=timezone.utc)
    r_quiet = run_daily_checkins(db, now_utc=quiet_utc)
    assert r_quiet["created"] == 0
    assert r_quiet["skipped_quiet"] == 1
    assert r_quiet["skipped_optout"] == 1

    # 2. Daytime (10:00 Asia/Karachi = 05:00 UTC) with FCM returning "revoked" -> inbox still created & device deactivated
    day_utc = datetime(2026, 12, 18, 5, 0, tzinfo=timezone.utc)
    r_day1 = run_daily_checkins(db, now_utc=day_utc, fcm_sender=lambda _tok, _nid: "revoked")
    assert r_day1["created"] == 1

    # 3. Duplicate scheduler retry on same day -> 0 extra messages (dedupe_key)
    r_day2 = run_daily_checkins(db, now_utc=day_utc)
    assert r_day2["created"] == 0
    assert r_day2["skipped_duplicate"] == 1

    # Verify revoked device was deactivated
    assert db.query(Device).filter(Device.active.is_(True)).count() == 0
    db.close()

    # Inbox accessible via REST resync for user 1; empty for opted-out user 2
    inbox_in = client.get("/api/v1/notifications", headers=h_in).json()
    assert len(inbox_in) == 1
    assert inbox_in[0]["read_at"] is None

    # Mark read
    nid = inbox_in[0]["id"]
    marked = client.patch(f"/api/v1/notifications/{nid}", headers=h_in)
    assert marked.status_code == 200 and marked.json()["read_at"] is not None

    assert client.get("/api/v1/notifications", headers=h_out).json() == []

    # Authenticated WebSocket connects and replies to ping
    with client.websocket_connect(f"/api/v1/ws?token={token_opted_in}") as ws:
        welcome = ws.receive_json()
        assert welcome["type"] == "connected"
        ws.send_text("ping")
        assert ws.receive_json()["type"] == "pong"
