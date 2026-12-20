"""Notification delivery, quiet hours, daily check-in dedupe, FCM fallback, and WS Hub (SRS §4.2, T-06)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, time, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.modules.auth.models import Device, User, UserProfile
from .models import Notification, OutboxEvent


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_hhmm(val: str) -> time:
    hh, mm = val.split(":")
    return time(int(hh), int(mm))


def is_within_quiet_hours(local_dt: datetime, quiet_start: str, quiet_end: str) -> bool:
    """Return True if local_dt falls inside [quiet_start, quiet_end] (handles overnight wrap)."""
    now_t = local_dt.time()
    start_t = _parse_hhmm(quiet_start)
    end_t = _parse_hhmm(quiet_end)
    if start_t <= end_t:
        return start_t <= now_t < end_t
    return now_t >= start_t or now_t < end_t


class UserScopedWebSocketHub:
    """Strictly user-scoped WebSocket connection registry (zero cross-user leakage, FR-18)."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections[user_id].add(ws)

    def disconnect(self, user_id: str, ws: WebSocket) -> None:
        self._connections[user_id].discard(ws)
        if not self._connections[user_id]:
            self._connections.pop(user_id, None)

    async def send_to_user(self, user_id: str, event_id: str, event_type: str, data: dict[str, Any]) -> int:
        payload = {"event_id": event_id, "type": event_type, "data": data}
        delivered = 0
        dead: list[WebSocket] = []
        for ws in list(self._connections.get(user_id, ())):
            try:
                await ws.send_json(payload)
                delivered += 1
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(user_id, ws)
        return delivered


ws_hub = UserScopedWebSocketHub()


def enqueue_outbox_event(
    db: Session,
    *,
    event_type: str,
    dedupe_key: str,
    payload: dict[str, Any],
) -> OutboxEvent:
    existing = db.query(OutboxEvent).filter(OutboxEvent.dedupe_key == dedupe_key).first()
    if existing is not None:
        return existing
    evt = OutboxEvent(
        event_type=event_type,
        dedupe_key=dedupe_key,
        payload_json=json.dumps(payload),
        state="pending",
    )
    db.add(evt)
    db.flush()
    return evt


def deliver_notification(
    db: Session,
    *,
    user_id: str,
    kind: str,
    dedupe_key: str,
    title: str,
    body: str,
    payload: dict[str, Any] | None = None,
    fcm_sender: Callable[[str, str], str] | None = None,
) -> tuple[Notification, bool]:
    """Store inbox item idempotently and send minimal FCM push (alert_id only, SRS §2.3).

    Returns (Notification, created_new).
    If FCM fails or is unconfigured, inbox entry remains accessible (FR-17, T-06).
    If FCM reports a revoked/unregistered token, that device is marked inactive.
    """
    existing = db.query(Notification).filter(Notification.dedupe_key == dedupe_key).first()
    if existing is not None:
        return existing, False

    notif = Notification(
        user_id=user_id,
        kind=kind,
        dedupe_key=dedupe_key,
        title=title,
        body=body,
        payload_json=json.dumps(payload or {}),
        delivery_status="inbox_only",
    )
    db.add(notif)
    db.flush()

    devices = db.query(Device).filter(Device.user_id == user_id, Device.active.is_(True)).all()
    if devices and fcm_sender is not None:
        any_sent = False
        for dev in devices:
            try:
                # SRS §2.3: FCM payload carries ONLY alert identifier, never financial/emotional PII
                status = fcm_sender(dev.fcm_token, notif.id)
                if status == "revoked":
                    dev.active = False
                elif status == "sent":
                    any_sent = True
            except Exception:
                # Best-effort external push: never block inbox storage
                continue
        notif.delivery_status = "push_sent" if any_sent else "push_failed_inbox_available"

    db.commit()
    db.refresh(notif)
    return notif, True


def run_daily_checkins(
    db: Session,
    *,
    now_utc: datetime | None = None,
    fcm_sender: Callable[[str, str], str] | None = None,
) -> dict[str, int]:
    """Schedule at most ONE daily check-in per opted-in user per local date (FR-16, T-06)."""
    now = now_utc or _utcnow()
    created = 0
    skipped_optout = 0
    skipped_quiet = 0
    skipped_duplicate = 0

    rows = (
        db.query(User, UserProfile)
        .join(UserProfile, User.id == UserProfile.user_id)
        .filter(User.status == "active")
        .all()
    )

    for user, profile in rows:
        if not profile.alerts_consent:
            skipped_optout += 1
            continue

        try:
            tz = ZoneInfo(profile.timezone or "Asia/Karachi")
        except Exception:
            tz = ZoneInfo("Asia/Karachi")
        local_now = now.astimezone(tz)

        if is_within_quiet_hours(local_now, profile.quiet_hours_start, profile.quiet_hours_end):
            skipped_quiet += 1
            continue

        local_date = local_now.date().isoformat()
        dedupe_key = f"daily_checkin:{user.id}:{local_date}"
        is_ur = profile.locale == "ur"
        title = "روزانہ پورٹ فولیو چیک اِن" if is_ur else "Daily Portfolio Check-in"
        body = (
            "اپنے ورچوئل پورٹ فولیو اور اہداف کا مختصر جائزہ لیں۔"
            if is_ur
            else "Take a calm moment to review your virtual portfolio and goals."
        )

        _, is_new = deliver_notification(
            db,
            user_id=user.id,
            kind="daily_checkin",
            dedupe_key=dedupe_key,
            title=title,
            body=body,
            payload={"local_date": local_date, "locale": profile.locale},
            fcm_sender=fcm_sender,
        )
        if is_new:
            created += 1
        else:
            skipped_duplicate += 1

    return {
        "created": created,
        "skipped_optout": skipped_optout,
        "skipped_quiet": skipped_quiet,
        "skipped_duplicate": skipped_duplicate,
    }
