"""Notification Inbox, Device Registration, News Feed, and Authenticated WebSocket routes (SRS §10)."""

from __future__ import annotations

from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.core.security import decode_access_token
from app.modules.auth.deps import AuthenticatedPrincipal, get_current_principal
from app.modules.auth.models import Device, User, UserSession
from app.modules.market.models import Instrument
from app.modules.market.news import NewsEvent, NewsInstrument
from .models import Notification
from .service import ws_hub

notify_router = APIRouter(tags=["notifications"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class NotificationItem(BaseModel):
    id: str
    kind: str
    title: str
    body: str
    delivery_status: str
    read_at: datetime | None
    created_at: datetime


class DeviceRegisterRequest(BaseModel):
    fcm_token: str = Field(..., min_length=8, max_length=255)
    platform: str = Field(default="android", pattern="^(android|ios|web)$")


class DeviceResponse(BaseModel):
    id: str
    platform: str
    active: bool


class NewsItemResponse(BaseModel):
    id: str
    source: str
    published_at: datetime
    title: str
    summary: str
    source_url: str
    major_flag: bool
    sentiment_score: float
    symbols: list[str]


@notify_router.get("/news", response_model=list[NewsItemResponse], tags=["market"])
def list_news(
    symbol: str | None = Query(default=None, max_length=16),
    limit: int = Query(default=30, ge=1, le=100),
    _principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[NewsItemResponse]:
    q = db.query(NewsEvent)
    if symbol:
        inst = db.query(Instrument).filter(Instrument.symbol == symbol.upper().strip()).first()
        if inst is None:
            return []
        q = q.join(NewsInstrument, NewsInstrument.news_id == NewsEvent.id).filter(
            NewsInstrument.instrument_id == inst.id
        )

    rows = q.order_by(NewsEvent.published_at.desc()).limit(limit).all()
    news_ids = [r.id for r in rows]
    sym_map: dict[str, list[str]] = {nid: [] for nid in news_ids}
    if news_ids:
        links = (
            db.query(NewsInstrument.news_id, Instrument.symbol)
            .join(Instrument, Instrument.id == NewsInstrument.instrument_id)
            .filter(NewsInstrument.news_id.in_(news_ids))
            .all()
        )
        for nid, sym in links:
            sym_map[nid].append(sym)

    return [
        NewsItemResponse(
            id=r.id,
            source=r.source,
            published_at=_as_utc(r.published_at),
            title=r.title,
            summary=r.summary,
            source_url=r.source_url,
            major_flag=r.major_flag,
            sentiment_score=r.sentiment_score,
            symbols=sorted(sym_map.get(r.id, [])),
        )
        for r in rows
    ]


@notify_router.get("/notifications", response_model=list[NotificationItem])
def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[NotificationItem]:
    q = db.query(Notification).filter(Notification.user_id == principal.user.id)
    if unread_only:
        q = q.filter(Notification.read_at.is_(None))
    rows = q.order_by(Notification.created_at.desc()).limit(limit).all()
    return [
        NotificationItem(
            id=r.id,
            kind=r.kind,
            title=r.title,
            body=r.body,
            delivery_status=r.delivery_status,
            read_at=_as_utc(r.read_at) if r.read_at else None,
            created_at=_as_utc(r.created_at),
        )
        for r in rows
    ]


@notify_router.patch("/notifications/{notification_id}", response_model=NotificationItem)
def mark_notification_read(
    notification_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> NotificationItem:
    notif = db.query(Notification).filter(Notification.id == notification_id).first()
    if notif is None:
        raise ApiError(404, "notification_not_found", "Notification not found.")
    if notif.user_id != principal.user.id:
        raise ApiError(403, "forbidden", "Access denied to this notification.")
    if notif.read_at is None:
        notif.read_at = _utcnow()
        db.commit()
        db.refresh(notif)
    return NotificationItem(
        id=notif.id,
        kind=notif.kind,
        title=notif.title,
        body=notif.body,
        delivery_status=notif.delivery_status,
        read_at=_as_utc(notif.read_at) if notif.read_at else None,
        created_at=_as_utc(notif.created_at),
    )


@notify_router.post("/devices", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
def register_device(
    payload: DeviceRegisterRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> DeviceResponse:
    device = Device(
        user_id=principal.user.id,
        fcm_token=payload.fcm_token,
        platform=payload.platform,
        active=True,
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return DeviceResponse(id=device.id, platform=device.platform, active=device.active)


@notify_router.delete("/devices/{device_id}", status_code=status.HTTP_200_OK)
def revoke_device(
    device_id: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    dev = db.query(Device).filter(Device.id == device_id).first()
    if dev is None:
        raise ApiError(404, "device_not_found", "Device not found.")
    if dev.user_id != principal.user.id:
        raise ApiError(403, "forbidden", "Access denied to this device.")
    dev.active = False
    db.commit()
    return {"status": "revoked"}


@notify_router.websocket("/ws")
async def websocket_stream(
    ws: WebSocket,
    token: str = Query(...),
    db: Session = Depends(get_db),
) -> None:
    """Authenticated, strictly user-scoped WebSocket event stream (SRS FR-18, T-06)."""
    try:
        payload = decode_access_token(token)
        user_id = payload["sub"]
        session_id = payload["sid"]
    except (jwt.InvalidTokenError, KeyError):
        await ws.close(code=4401)
        return

    session = (
        db.query(UserSession)
        .filter(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        .first()
    )
    user = db.query(User).filter(User.id == user_id, User.status == "active").first()
    if session is None or user is None:
        await ws.close(code=4401)
        return

    await ws_hub.connect(user_id, ws)
    await ws.send_json({"event_id": "welcome", "type": "connected", "data": {"user_id": user_id}})
    try:
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_json({"event_id": "pong", "type": "pong", "data": {}})
    except WebSocketDisconnect:
        ws_hub.disconnect(user_id, ws)
