"""Pydantic request/response contracts for Auth & Profile APIs (SRS §10)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(default="Investor", min_length=1, max_length=120)
    locale: str = Field(default="en", pattern="^(en|ur)$")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user_id: str
    role: str


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=16)


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(..., min_length=16)
    new_password: str = Field(..., min_length=8, max_length=128)


class ProfileResponse(BaseModel):
    user_id: str
    email: str
    role: str
    display_name: str
    goal: str | None
    horizon_years: int
    risk_tolerance: str
    locale: str
    timezone: str
    coaching_consent: bool
    alerts_consent: bool
    simulation_acknowledged: bool
    checkin_local_time: str
    quiet_hours_start: str
    quiet_hours_end: str


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    goal: str | None = Field(default=None, max_length=120)
    horizon_years: int | None = Field(default=None, ge=1, le=50)
    risk_tolerance: str | None = Field(default=None, pattern="^(low|medium|high)$")
    locale: str | None = Field(default=None, pattern="^(en|ur)$")
    timezone: str | None = Field(default=None, max_length=64)
    coaching_consent: bool | None = None
    alerts_consent: bool | None = None
    simulation_acknowledged: bool | None = None
    checkin_local_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    quiet_hours_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    quiet_hours_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class DataExportResponse(BaseModel):
    exported_at: datetime
    profile: ProfileResponse
    active_session_count: int
