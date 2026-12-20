"""SRS T-01 Acceptance Tests: Auth, Sessions, Profile, Consent, Opt-out, Export, Deletion."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import create_app


@pytest.fixture()
def client() -> TestClient:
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
    return TestClient(app)


def test_t01_register_duplicate_login_refresh_and_revoke(client: TestClient) -> None:
    # 1. Health endpoints
    assert client.get("/api/v1/health/live").status_code == 200

    # 2. Register investor
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "ali@stockdost.pk",
            "password": "StrongPassword123!",
            "display_name": "Ali",
            "locale": "en",
        },
    )
    assert reg.status_code == 201
    tokens = reg.json()
    assert tokens["access_token"]
    assert tokens["refresh_token"]
    assert tokens["role"] == "investor"

    # 3. Duplicate email rejected (SRS FR-01)
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "ALI@stockdost.pk", "password": "StrongPassword123!"},
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "email_already_registered"
    assert dup.json()["request_id"]

    # 4. Refresh token rotates and revokes old token
    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # Reusing rotated refresh token fails
    reused = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert reused.status_code == 401

    # 5. Logout revokes active session
    headers = {"Authorization": f"Bearer {new_tokens['access_token']}"}
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/me/profile", headers=headers).status_code == 401


def test_t01_profile_persistence_coaching_opt_out_and_ml_integration(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "sara@stockdost.pk", "password": "StrongPassword123!", "display_name": "Sara"},
    )
    access = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {access}"}

    # Default coaching_consent is False (FR-03 separate consent)
    prof = client.get("/api/v1/me/profile", headers=headers).json()
    assert prof["coaching_consent"] is False
    assert prof["timezone"] == "Asia/Karachi"

    # ML evaluate respects opt-out (FR-03, T-01)
    sample_eval_payload = {
        "coaching_enabled": True,
        "valuation_complete_and_fresh": True,
        "major_verified_news_active": False,
        "user_reason": "market_fear",
        "is_user_initiated": True,
        "features": {
            "drawdown_1d_pct": 6.0,
            "drawdown_5d_pct": 10.0,
            "drawdown_velocity": 2.8,
            "portfolio_volatility_10d": 2.1,
            "pgr_plr_spread": -0.3,
            "trades_last_7d": 5,
            "sell_concentration_ratio": 0.75,
            "confirmed_fear_count_30d": 2,
            "review_skip_rate_30d": 0.3,
            "days_since_last_loss_realized": 2.0,
            "explicit_fear_intent": 1,
            "risk_tolerance_ordinal": 1,
            "horizon_mismatch_flag": 1,
            "news_sentiment_score": -0.7,
        },
    }
    res_opted_out = client.post("/api/v1/behavior/evaluate", json=sample_eval_payload, headers=headers)
    assert res_opted_out.status_code == 200
    assert res_opted_out.json()["policy"] == "coaching_disabled"
    assert res_opted_out.json()["score"] is None

    # Update profile + opt-in to coaching + switch to Urdu
    upd = client.patch(
        "/api/v1/me/profile",
        json={
            "goal": "Long-term wealth",
            "horizon_years": 7,
            "risk_tolerance": "low",
            "locale": "ur",
            "coaching_consent": True,
            "alerts_consent": True,
        },
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["locale"] == "ur"
    assert upd.json()["coaching_consent"] is True

    # Now ML evaluation scores with TreeSHAP explanations
    res_opted_in = client.post("/api/v1/behavior/evaluate", json=sample_eval_payload, headers=headers)
    assert res_opted_in.status_code == 200
    body = res_opted_in.json()
    assert body["score"] is not None and body["score"] >= 70
    assert body["policy"] == "voluntary_guided_review"
    assert len(body["top_factors"]) == 3

    # Export data & delete account (FR-04)
    exp = client.get("/api/v1/me/export", headers=headers)
    assert exp.status_code == 200
    assert exp.json()["profile"]["goal"] == "Long-term wealth"

    deleted = client.delete("/api/v1/me", headers=headers)
    assert deleted.status_code == 200

    # Deleted account session is immediately revoked
    assert client.get("/api/v1/me/profile", headers=headers).status_code == 401
