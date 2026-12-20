"""SRS T-08, T-09 & T-10 Acceptance Tests: Replay Isolation, Admin RBAC/Kill Switch, & NFR-01 Latency."""

from __future__ import annotations

import statistics
import time
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import create_app
from app.modules.auth.models import AuditLog, User
from app.modules.market.fixture_importer import import_fixture_file
from app.modules.market.models import Instrument
from app.modules.notify.models import JobRecord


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


def _register(client: TestClient, email: str) -> dict[str, str]:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "display_name": "Investor"},
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_t08_replay_zero_future_leak_reproducibility_and_live_isolation(env) -> None:
    """SRS T-08: Future events inaccessible; identical actions -> identical P&L; live portfolio unchanged."""
    client, SessionLocal = env
    headers = _register(client, "t08@stockdost.pk")

    db = SessionLocal()
    import_fixture_file(db)
    db.close()

    # Create a live paper portfolio first -> must remain completely untouched by replay!
    live_port = client.post("/api/v1/portfolios", json={"name": "Live Paper"}, headers=headers).json()

    def _run_identical_replay() -> dict:
        r0 = client.post("/api/v1/replays", json={"starting_cash": "50000.0000"}, headers=headers).json()
        # Step 0 must ONLY expose step 0 news (1 item, zero future items!)
        assert len(r0["visible_news"]) == 1
        assert r0["visible_quotes"]["HBL"] == "150.0000"
        rid = r0["replay_id"]

        # Buy 100 HBL @ 150 at step 0
        client.post(
            f"/api/v1/replays/{rid}/trades",
            json={"side": "BUY", "symbol": "HBL", "quantity": 100},
            headers=headers,
        )
        # Step through crash & recovery to final step
        for _ in range(5):
            client.post(f"/api/v1/replays/{rid}/step", headers=headers)
        return client.post(f"/api/v1/replays/{rid}/finish", headers=headers).json()

    run_a = _run_identical_replay()
    run_b = _run_identical_replay()

    # Reproducibility: identical actions yield identical numeric equity & unrealized P&L
    assert Decimal(run_a["equity"]) == Decimal(run_b["equity"]) == Decimal("50600.0000")
    assert Decimal(run_a["unrealized_pnl"]) == Decimal(run_b["unrealized_pnl"]) == Decimal("600.0000")
    assert len(run_a["visible_news"]) == 6

    # Illustrative comparison includes non-causal disclaimer (FR-32)
    cmp = client.get(
        f"/api/v1/replays/compare?run_a={run_a['replay_id']}&run_b={run_b['replay_id']}",
        headers=headers,
    ).json()
    assert "not causal proof" in cmp["disclaimer"].lower()

    # Live paper portfolio is completely untouched
    live_after = client.get(f"/api/v1/portfolios/{live_port['id']}", headers=headers).json()
    assert Decimal(live_after["cash"]) == Decimal("50000.0000")
    assert live_after["holdings"] == []


def test_t09_admin_rbac_audit_job_retry_and_ai_kill_switch(env) -> None:
    """SRS T-09: Investor denied admin (403); retry audited; AI kill switch keeps paper trading working."""
    client, SessionLocal = env
    inv_headers = _register(client, "investor@stockdost.pk")
    admin_headers = _register(client, "admin@stockdost.pk")

    # Promote second account to admin in DB & insert a failed job
    db = SessionLocal()
    import_fixture_file(db)
    admin_user = db.query(User).filter(User.email == "admin@stockdost.pk").first()
    admin_user.role = "admin"
    failed_job = JobRecord(kind="quote_refresh", dedupe_key="failed-job-1", status="failed", attempts=3, error_code="TIMEOUT")
    db.add(failed_job)
    db.commit()
    job_id = failed_job.id
    hbl_id = db.query(Instrument).filter(Instrument.symbol == "HBL").first().id
    db.close()

    # Re-login admin so JWT carries role='admin'
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@stockdost.pk", "password": "StrongPassword123!"},
    ).json()
    admin_headers = {"Authorization": f"Bearer {admin_login['access_token']}"}

    # 1. Investor denied admin endpoints (403)
    assert client.get("/api/v1/admin/health", headers=inv_headers).status_code == 403
    assert client.patch("/api/v1/admin/policy", json={"ai_enabled": False}, headers=inv_headers).status_code == 403

    # 2. Admin operational health works without exposing private chat text
    health = client.get("/api/v1/admin/health", headers=admin_headers)
    assert health.status_code == 200
    assert health.json()["failed_jobs"] == 1
    assert "messages" not in health.json()

    # 3. Retry failed job creates immutable audit event
    retry = client.post(f"/api/v1/admin/jobs/{job_id}/retry", headers=admin_headers)
    assert retry.status_code == 200
    assert retry.json()["status"] == "queued"

    # 4. Global AI kill switch disables live LLM while preserving paper trading
    ks = client.patch("/api/v1/admin/policy", json={"ai_enabled": False}, headers=admin_headers)
    assert ks.status_code == 200 and ks.json()["ai_enabled"] is False

    # Chat falls back safely when AI is globally disabled
    tid = client.post("/api/v1/chat/threads", json={"title": "Kill Switch Test"}, headers=inv_headers).json()["id"]
    msg = client.post(f"/api/v1/chat/threads/{tid}/messages", json={"message": "Hello"}, headers=inv_headers).json()
    assert msg["status"] == "fallback"

    # Paper trading still works cleanly!
    pid = client.post("/api/v1/portfolios", json={"name": "Still Working"}, headers=inv_headers).json()["id"]
    trade = client.post(
        f"/api/v1/portfolios/{pid}/trades",
        json={"side": "BUY", "instrument_id": hbl_id, "quantity": 10},
        headers={**inv_headers, "Idempotency-Key": "kill-switch-trade-1"},
    )
    assert trade.status_code == 201

    db = SessionLocal()
    audit_actions = [a.action for a in db.query(AuditLog).all()]
    db.close()
    assert "admin_job_retry" in audit_actions
    assert "admin_policy_update" in audit_actions


def test_t10_nfr01_latency_auth_isolation_and_secret_scan(env) -> None:
    """SRS T-10: p95 read <= 500ms, trade <= 1000ms, cross-user 403 isolation, zero hardcoded secrets."""
    client, SessionLocal = env
    h1 = _register(client, "user1@stockdost.pk")
    h2 = _register(client, "user2@stockdost.pk")

    db = SessionLocal()
    import_fixture_file(db)
    hbl_id = db.query(Instrument).filter(Instrument.symbol == "HBL").first().id
    db.close()

    p1 = client.post("/api/v1/portfolios", json={"name": "User1 Port"}, headers=h1).json()["id"]

    # Cross-user ownership isolation (NFR-04)
    assert client.get(f"/api/v1/portfolios/{p1}", headers=h2).status_code == 403

    # Latency benchmark (50 read requests + 15 paper trade commits)
    read_ms: list[float] = []
    for _ in range(50):
        t0 = time.perf_counter()
        r = client.get(f"/api/v1/portfolios/{p1}", headers=h1)
        assert r.status_code == 200
        read_ms.append((time.perf_counter() - t0) * 1000.0)

    trade_ms: list[float] = []
    for i in range(15):
        t0 = time.perf_counter()
        r = client.post(
            f"/api/v1/portfolios/{p1}/trades",
            json={"side": "BUY", "instrument_id": hbl_id, "quantity": 1},
            headers={**h1, "Idempotency-Key": f"perf-trade-{i}"},
        )
        assert r.status_code == 201
        trade_ms.append((time.perf_counter() - t0) * 1000.0)

    p95_read = statistics.quantiles(read_ms, n=20)[18]
    p95_trade = statistics.quantiles(trade_ms, n=20)[18]
    assert p95_read <= 500.0, f"p95 read {p95_read:.1f}ms exceeded 500ms"
    assert p95_trade <= 1000.0, f"p95 trade {p95_trade:.1f}ms exceeded 1000ms"

    # Secret scan: ensure no real Gemini API keys were committed inside backend/app/*.py
    app_dir = Path(__file__).resolve().parents[1] / "app"
    for py_file in app_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        assert "AQ.Ab8" not in content, f"Hardcoded API key detected in {py_file}"
        assert "AIzaSy" not in content, f"Hardcoded API key detected in {py_file}"
