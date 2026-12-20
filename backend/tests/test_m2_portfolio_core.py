"""SRS T-02 & T-03 Acceptance Tests: Portfolio Ledger, Decimal P&L, Concurrency & Idempotency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import create_app
from app.modules.market.fixture_importer import import_fixture_file, import_fixture_payload
from app.modules.market.models import Dataset, Instrument, QuarantinedQuoteRow, Quote
from app.modules.portfolio.models import CashLedgerEntry, Portfolio
from app.modules.portfolio.schemas import TradeCreateRequest
from app.modules.portfolio.service import create_portfolio, execute_trade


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


def _register_and_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "display_name": "Ali"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_t02_exact_decimal_pnl_reconciliation(env) -> None:
    """SRS T-02:
    Start PKR 50,000 -> Buy 100 @ 100 -> cash 40,000.
    Quote rises to 110 -> equity 51,000, unrealized P&L 1,000.
    Sell 40 @ 110 -> cash 44,400, realized P&L 400, remaining unrealized P&L 600.
    """
    client, SessionLocal = env
    headers = _register_and_headers(client, "t02@stockdost.pk")

    db = SessionLocal()
    ds = Dataset(version="t02_v1", mode="fixture", provenance="test")
    db.add(ds)
    db.flush()
    inst = Instrument(symbol="TESTCO", name="Test Corp", sector="Banks", exchange="PSX", currency="PKR")
    db.add(inst)
    db.flush()
    t1 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    db.add(Quote(instrument_id=inst.id, dataset_id=ds.id, source="t02", mode="fixture", as_of=t1, price=Decimal("100.0000")))
    db.commit()
    inst_id = inst.id
    ds_id = ds.id
    db.close()

    # Create paper portfolio with PKR 50,000
    p_resp = client.post(
        "/api/v1/portfolios",
        json={"name": "Paper Main", "mode": "paper", "starting_cash": "50000.0000"},
        headers=headers,
    )
    assert p_resp.status_code == 201
    pid = p_resp.json()["id"]

    # Buy 100 @ 100
    buy_resp = client.post(
        f"/api/v1/portfolios/{pid}/trades",
        json={"side": "BUY", "instrument_id": inst_id, "quantity": 100},
        headers={**headers, "Idempotency-Key": "t02-buy-1"},
    )
    assert buy_resp.status_code == 201
    assert Decimal(buy_resp.json()["cash_after"]) == Decimal("40000.0000")

    # Quote rises to 110
    db = SessionLocal()
    t2 = datetime(2026, 12, 18, 11, 0, tzinfo=timezone.utc)
    db.add(Quote(instrument_id=inst_id, dataset_id=ds_id, source="t02", mode="fixture", as_of=t2, price=Decimal("110.0000")))
    db.commit()
    db.close()

    summary1 = client.get(f"/api/v1/portfolios/{pid}", headers=headers).json()
    assert Decimal(summary1["cash"]) == Decimal("40000.0000")
    assert Decimal(summary1["equity"]) == Decimal("51000.0000")
    assert Decimal(summary1["unrealized_pnl"]) == Decimal("1000.0000")

    # Sell 40 @ 110
    sell_resp = client.post(
        f"/api/v1/portfolios/{pid}/trades",
        json={"side": "SELL", "instrument_id": inst_id, "quantity": 40},
        headers={**headers, "Idempotency-Key": "t02-sell-1"},
    )
    assert sell_resp.status_code == 201
    assert Decimal(sell_resp.json()["cash_after"]) == Decimal("44400.0000")
    assert Decimal(sell_resp.json()["realized_pnl_delta"]) == Decimal("400.0000")

    summary2 = client.get(f"/api/v1/portfolios/{pid}", headers=headers).json()
    assert Decimal(summary2["cash"]) == Decimal("44400.0000")
    assert Decimal(summary2["realized_pnl"]) == Decimal("400.0000")
    assert Decimal(summary2["unrealized_pnl"]) == Decimal("600.0000")
    assert Decimal(summary2["equity"]) == Decimal("51000.0000")
    assert summary2["holdings"][0]["quantity"] == 60


def test_t03_idempotency_replay_conflict_and_concurrent_overspend_guard(tmp_path: Path, env) -> None:
    """SRS T-03:
    - Retry with same Idempotency-Key returns 200 with ONE ledger effect.
    - Same Idempotency-Key with different body returns 409.
    - Concurrent buy requests exceeding available cash: at most ONE commits, cash never negative.
    """
    client, SessionLocal = env
    headers = _register_and_headers(client, "t03@stockdost.pk")

    db = SessionLocal()
    import_fixture_file(db)
    hbl = db.query(Instrument).filter(Instrument.symbol == "HBL").first()
    assert hbl is not None
    hbl_id = hbl.id
    db.close()

    pid = client.post(
        "/api/v1/portfolios",
        json={"name": "Paper T03", "mode": "paper", "starting_cash": "50000.0000"},
        headers=headers,
    ).json()["id"]

    # First buy: 100 HBL @ 152.50 = 15,250
    r1 = client.post(
        f"/api/v1/portfolios/{pid}/trades",
        json={"side": "BUY", "instrument_id": hbl_id, "quantity": 100},
        headers={**headers, "Idempotency-Key": "idem-same-1"},
    )
    assert r1.status_code == 201

    # Replay with identical key & body -> 200 OK, exact same trade_id, single ledger debit
    r2 = client.post(
        f"/api/v1/portfolios/{pid}/trades",
        json={"side": "BUY", "instrument_id": hbl_id, "quantity": 100},
        headers={**headers, "Idempotency-Key": "idem-same-1"},
    )
    assert r2.status_code == 200
    assert r2.json()["trade_id"] == r1.json()["trade_id"]

    db = SessionLocal()
    buy_debits = db.query(CashLedgerEntry).filter(
        CashLedgerEntry.portfolio_id == pid, CashLedgerEntry.entry_type == "buy_debit"
    ).count()
    db.close()
    assert buy_debits == 1

    # Same key with DIFFERENT quantity -> 409 Conflict
    r_conflict = client.post(
        f"/api/v1/portfolios/{pid}/trades",
        json={"side": "BUY", "instrument_id": hbl_id, "quantity": 200},
        headers={**headers, "Idempotency-Key": "idem-same-1"},
    )
    assert r_conflict.status_code == 409
    assert r_conflict.json()["code"] == "idempotency_conflict"

    # File-backed SQLite concurrency test (5 concurrent buys of 200 HBL = 30,500 each against 50,000 cash -> only 1 commits)
    db_file = tmp_path / "concurrency.db"
    conc_engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False, "timeout": 15})
    Base.metadata.create_all(bind=conc_engine)
    ConcSession = sessionmaker(bind=conc_engine, autocommit=False, autoflush=False)

    s0 = ConcSession()
    import_fixture_file(s0)
    hbl_c = s0.query(Instrument).filter(Instrument.symbol == "HBL").first()
    assert hbl_c is not None
    p_c = create_portfolio(s0, user_id="u-conc", name="Conc", mode="paper", starting_cash=Decimal("50000.0000"))
    conc_pid, conc_inst_id = p_c.id, hbl_c.id
    s0.close()

    def _attempt_buy(idx: int) -> str:
        s = ConcSession()
        try:
            p = s.query(Portfolio).filter(Portfolio.id == conc_pid).first()
            assert p is not None
            execute_trade(
                s,
                portfolio=p,
                req=TradeCreateRequest(side="BUY", instrument_id=conc_inst_id, quantity=200),
                idem_key=f"conc-{idx}",
            )
            return "committed"
        except Exception:
            return "rejected"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        outcomes = list(pool.map(_attempt_buy, range(5)))

    assert outcomes.count("committed") == 1
    s_check = ConcSession()
    p_final = s_check.query(Portfolio).filter(Portfolio.id == conc_pid).first()
    assert p_final is not None and Decimal(p_final.cash) == Decimal("19500.0000")
    s_check.close()
    conc_engine.dispose()


def test_fr09_manual_tracking_isolation_and_fr10_quarantine(env) -> None:
    client, SessionLocal = env
    headers = _register_and_headers(client, "manual@stockdost.pk")

    db = SessionLocal()
    summary = import_fixture_payload(
        db,
        {
            "dataset_version": "quarantine_test_v1",
            "mode": "fixture",
            "provenance": "unit test",
            "instruments": [{"symbol": "HBL", "name": "Habib Bank Ltd.", "sector": "Banks"}],
            "quotes": [
                {"symbol": "HBL", "price": "152.50", "as_of": "2026-12-18T10:00:00Z", "source": "qtest"},
                {"symbol": "HBL", "price": "-5.00", "as_of": "2026-12-18T10:05:00Z", "source": "qtest"},
                {"symbol": "UNKNOWN", "price": "100.00", "as_of": "2026-12-18T10:05:00Z", "source": "qtest"},
            ],
        },
    )
    assert summary.quotes_inserted == 1
    assert summary.rows_quarantined == 2
    assert db.query(QuarantinedQuoteRow).count() == 2
    hbl_id = db.query(Instrument).filter(Instrument.symbol == "HBL").first().id
    db.close()

    # Manual-tracking portfolio has NO fictitious paper cash balance (SRS §9, FR-09)
    m_port = client.post(
        "/api/v1/portfolios",
        json={"name": "External CDC Holdings", "mode": "manual"},
        headers=headers,
    ).json()
    assert m_port["mode"] == "manual"
    assert m_port["cash"] is None
    assert m_port["is_simulation"] is False

    m_trade = client.post(
        f"/api/v1/portfolios/{m_port['id']}/trades",
        json={
            "side": "BUY",
            "instrument_id": hbl_id,
            "quantity": 50,
            "manual_price": "140.0000",
            "manual_executed_at": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
        },
        headers={**headers, "Idempotency-Key": "manual-1"},
    )
    assert m_trade.status_code == 201
    assert m_trade.json()["self_reported"] is True
    assert m_trade.json()["cash_after"] is None
