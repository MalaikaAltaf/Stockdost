"""Auth, Profile, Consent, Export & Deletion routes (SRS FR-01 to FR-04, §10)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import ApiError
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from .deps import AuthenticatedPrincipal, get_current_principal
from .models import AuditLog, PasswordResetToken, User, UserProfile, UserSession
from .schemas import (
    DataExportResponse,
    LoginRequest,
    LogoutRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)

auth_router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(prefix="/me", tags=["profile"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _issue_session_tokens(db: Session, user: User) -> TokenResponse:
    settings = get_settings()
    raw_refresh = generate_opaque_token(32)
    session = UserSession(
        user_id=user.id,
        refresh_hash=hash_token(raw_refresh),
        expires_at=_utcnow() + timedelta(days=settings.jwt_refresh_expire_days),
    )
    db.add(session)
    db.flush()

    access = create_access_token(user_id=user.id, role=user.role, session_id=session.id)
    return TokenResponse(
        access_token=access,
        refresh_token=raw_refresh,
        expires_in_seconds=settings.jwt_access_expire_minutes * 60,
        user_id=user.id,
        role=user.role,
    )


def _profile_to_response(user: User, profile: UserProfile) -> ProfileResponse:
    return ProfileResponse(
        user_id=user.id,
        email=user.email,
        role=user.role,
        display_name=profile.display_name,
        goal=profile.goal,
        horizon_years=profile.horizon_years,
        risk_tolerance=profile.risk_tolerance,
        locale=profile.locale,
        timezone=profile.timezone,
        coaching_consent=profile.coaching_consent,
        alerts_consent=profile.alerts_consent,
        simulation_acknowledged=profile.simulation_acknowledged,
        checkin_local_time=profile.checkin_local_time,
        quiet_hours_start=profile.quiet_hours_start,
        quiet_hours_end=profile.quiet_hours_end,
    )


@auth_router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    normalized_email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing is not None:
        raise ApiError(409, "email_already_registered", "An account with this email already exists.")

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role="investor",
        status="active",
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        display_name=payload.display_name.strip(),
        locale=payload.locale,
        timezone="Asia/Karachi",
        coaching_consent=False,  # Explicit opt-in required per SRS FR-03
        alerts_consent=False,
    )
    db.add(profile)
    tokens = _issue_session_tokens(db, user)
    db.commit()
    return tokens


@auth_router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    normalized_email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == normalized_email, User.status == "active").first()
    if user is None or not verify_password(user.password_hash, payload.password):
        raise ApiError(401, "invalid_credentials", "Invalid email or password.")

    tokens = _issue_session_tokens(db, user)
    db.commit()
    return tokens


@auth_router.post("/refresh", response_model=TokenResponse)
def refresh_token(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    hashed = hash_token(payload.refresh_token)
    session = db.query(UserSession).filter(UserSession.refresh_hash == hashed).first()
    if session is None or session.revoked_at is not None:
        raise ApiError(401, "invalid_refresh_token", "Refresh token is invalid or revoked.")

    if _as_utc(session.expires_at) <= _utcnow():
        raise ApiError(401, "refresh_token_expired", "Refresh token has expired.")

    user = db.query(User).filter(User.id == session.user_id, User.status == "active").first()
    if user is None:
        raise ApiError(401, "account_inactive", "Account is inactive or deleted.")

    # Rotate refresh token (revoke old session, issue fresh one)
    session.revoked_at = _utcnow()
    tokens = _issue_session_tokens(db, user)
    db.commit()
    return tokens


@auth_router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    payload: LogoutRequest | None = None,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    now = _utcnow()
    principal.session.revoked_at = now
    if payload and payload.refresh_token:
        extra = (
            db.query(UserSession)
            .filter(
                UserSession.refresh_hash == hash_token(payload.refresh_token),
                UserSession.user_id == principal.user.id,
            )
            .first()
        )
        if extra is not None:
            extra.revoked_at = now
    db.commit()
    return {"status": "logged_out"}


@auth_router.post("/password-reset/request", status_code=status.HTTP_200_OK)
def request_password_reset(payload: PasswordResetRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    settings = get_settings()
    normalized_email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == normalized_email, User.status == "active").first()
    response: dict[str, str] = {
        "status": "reset_requested",
        "message": "If an account exists for this email, a reset token has been generated.",
    }
    if user is not None:
        raw_token = generate_opaque_token(24)
        record = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=_utcnow() + timedelta(minutes=settings.password_reset_expire_minutes),
        )
        db.add(record)
        db.commit()
        if settings.app_env in {"development", "test"}:
            response["dev_reset_token"] = raw_token
    return response


@auth_router.post("/password-reset/confirm", status_code=status.HTTP_200_OK)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest, db: Session = Depends(get_db)
) -> dict[str, str]:
    now = _utcnow()
    record = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == hash_token(payload.token))
        .first()
    )
    if record is None or record.used_at is not None or _as_utc(record.expires_at) <= now:
        raise ApiError(400, "invalid_reset_token", "Password reset token is invalid or expired.")

    user = db.query(User).filter(User.id == record.user_id, User.status == "active").first()
    if user is None:
        raise ApiError(404, "account_not_found", "Account not found.")

    user.password_hash = hash_password(payload.new_password)
    record.used_at = now
    # Revoke all existing sessions on password change
    db.query(UserSession).filter(
        UserSession.user_id == user.id, UserSession.revoked_at.is_(None)
    ).update({"revoked_at": now})
    db.commit()
    return {"status": "password_updated"}


@me_router.get("/profile", response_model=ProfileResponse)
def get_profile(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = db.query(UserProfile).filter(UserProfile.user_id == principal.user.id).first()
    if profile is None:
        raise ApiError(404, "profile_not_found", "User profile not found.")
    return _profile_to_response(principal.user, profile)


@me_router.patch("/profile", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = db.query(UserProfile).filter(UserProfile.user_id == principal.user.id).first()
    if profile is None:
        raise ApiError(404, "profile_not_found", "User profile not found.")

    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(profile, field_name, value)
    db.commit()
    db.refresh(profile)
    return _profile_to_response(principal.user, profile)


@me_router.get("/export", response_model=DataExportResponse)
def export_my_data(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> DataExportResponse:
    profile = db.query(UserProfile).filter(UserProfile.user_id == principal.user.id).first()
    if profile is None:
        raise ApiError(404, "profile_not_found", "User profile not found.")
    active_sessions = (
        db.query(UserSession)
        .filter(UserSession.user_id == principal.user.id, UserSession.revoked_at.is_(None))
        .count()
    )
    return DataExportResponse(
        exported_at=_utcnow(),
        profile=_profile_to_response(principal.user, profile),
        active_session_count=active_sessions,
    )


@me_router.delete("", status_code=status.HTTP_200_OK)
def delete_my_account(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    now = _utcnow()
    user = principal.user
    user.status = "deleted"
    user.deleted_at = now
    user.email = f"deleted-{user.id}@anonymized.stockdost.local"

    profile = db.query(UserProfile).filter(UserProfile.user_id == user.id).first()
    if profile is not None:
        profile.display_name = "Deleted User"
        profile.goal = None
        profile.coaching_consent = False
        profile.alerts_consent = False

    db.query(UserSession).filter(
        UserSession.user_id == user.id, UserSession.revoked_at.is_(None)
    ).update({"revoked_at": now})

    db.add(
        AuditLog(
            actor_id=user.id,
            action="account_deleted",
            resource_id=user.id,
            metadata_json=json.dumps({"revoked_sessions": True}),
        )
    )
    db.commit()
    return {"status": "account_deleted"}
