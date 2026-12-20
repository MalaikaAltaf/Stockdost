"""Authentication & RBAC FastAPI dependencies."""

from __future__ import annotations

from dataclasses import dataclass

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.core.security import decode_access_token
from .models import User, UserSession

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user: User
    session: UserSession


def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AuthenticatedPrincipal:
    if credentials is None or not credentials.credentials:
        raise ApiError(401, "unauthorized", "Missing bearer access token.")

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise ApiError(401, "token_expired", "Access token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise ApiError(401, "invalid_token", "Invalid access token.") from exc

    user_id = payload.get("sub")
    session_id = payload.get("sid")
    if not user_id or not session_id:
        raise ApiError(401, "invalid_token", "Token payload incomplete.")

    session = (
        db.query(UserSession)
        .filter(UserSession.id == session_id, UserSession.user_id == user_id)
        .first()
    )
    if session is None or session.revoked_at is not None:
        raise ApiError(401, "session_revoked", "Session has been revoked.")

    user = db.query(User).filter(User.id == user_id, User.status == "active").first()
    if user is None:
        raise ApiError(401, "account_inactive", "Account is inactive or deleted.")

    return AuthenticatedPrincipal(user=user, session=session)


def require_admin(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> AuthenticatedPrincipal:
    if principal.user.role != "admin":
        raise ApiError(403, "forbidden", "Administrator privileges required.")
    return principal
