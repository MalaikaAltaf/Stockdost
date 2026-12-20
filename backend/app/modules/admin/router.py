"""SystemPolicy model & Admin Operations routes (SRS FR-33..36, T-09)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.core.database import Base, get_db
from app.core.errors import ApiError
from app.modules.auth.deps import AuthenticatedPrincipal, require_admin
from app.modules.auth.models import AuditLog
from app.modules.market.fixture_importer import import_fixture_file
from app.modules.market.models import QuarantinedQuoteRow, Quote
from app.modules.notify.models import JobRecord, OutboxEvent

admin_router = APIRouter(prefix="/admin", tags=["admin"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SystemPolicy(Base):
    __tablename__ = "system_policy"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    active_ml_version: Mapped[str] = mapped_column(String(64), default="behavioral_lgbm_v1", nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


def get_or_create_policy(db: Session) -> SystemPolicy:
    policy = db.query(SystemPolicy).filter(SystemPolicy.id == 1).first()
    if policy is None:
        policy = SystemPolicy(id=1, ai_enabled=True, notifications_enabled=True)
        db.add(policy)
        db.commit()
        db.refresh(policy)
    return policy


class PolicyUpdateRequest(BaseModel):
    ai_enabled: bool | None = None
    notifications_enabled: bool | None = None
    active_ml_version: str | None = None


@admin_router.get("/health")
def admin_operational_health(
    _admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Admin-only operational dashboard; NEVER exposes private user chat text (FR-33, T-09)."""
    policy = get_or_create_policy(db)
    latest_quote = db.query(Quote).order_by(Quote.as_of.desc()).first()
    return {
        "status": "healthy",
        "quotes_total": db.query(Quote).count(),
        "latest_quote_as_of": latest_quote.as_of.isoformat() if latest_quote else None,
        "quarantined_quotes": db.query(QuarantinedQuoteRow).count(),
        "failed_jobs": db.query(JobRecord).filter(JobRecord.status == "failed").count(),
        "pending_outbox_events": db.query(OutboxEvent).filter(OutboxEvent.state == "pending").count(),
        "policy": {
            "ai_enabled": policy.ai_enabled,
            "notifications_enabled": policy.notifications_enabled,
            "active_ml_version": policy.active_ml_version,
        },
    }


@admin_router.post("/imports", status_code=status.HTTP_200_OK)
def admin_import_fixture(
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    summary = import_fixture_file(db)
    db.add(
        AuditLog(
            actor_id=admin.user.id,
            action="admin_fixture_import",
            resource_id=summary.dataset_version,
            metadata_json=json.dumps(
                {
                    "quotes_inserted": summary.quotes_inserted,
                    "skipped": summary.quotes_skipped_duplicate,
                    "quarantined": summary.rows_quarantined,
                }
            ),
        )
    )
    db.commit()
    return {
        "dataset_version": summary.dataset_version,
        "quotes_inserted": summary.quotes_inserted,
        "quotes_skipped_duplicate": summary.quotes_skipped_duplicate,
        "rows_quarantined": summary.rows_quarantined,
    }


@admin_router.post("/jobs/{job_id}/retry", status_code=status.HTTP_200_OK)
def admin_retry_job(
    job_id: str,
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    job = db.query(JobRecord).filter(JobRecord.id == job_id).first()
    if job is None:
        raise ApiError(404, "job_not_found", "Job record not found.")
    if job.status != "failed":
        raise ApiError(409, "job_not_retryable", f"Job in state '{job.status}' cannot be retried.")

    job.status = "queued"
    job.attempts += 1
    job.error_code = None
    db.add(
        AuditLog(
            actor_id=admin.user.id,
            action="admin_job_retry",
            resource_id=job.id,
            metadata_json=json.dumps({"attempts": job.attempts, "kind": job.kind}),
        )
    )
    db.commit()
    return {"job_id": job.id, "status": job.status, "attempts": job.attempts}


@admin_router.patch("/policy", status_code=status.HTTP_200_OK)
def admin_update_policy(
    payload: PolicyUpdateRequest,
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Update global kill switches (AI / notifications) with immutable audit record (FR-35, T-09)."""
    policy = get_or_create_policy(db)
    changes = payload.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(policy, k, v)
    policy.updated_by = admin.user.id

    db.add(
        AuditLog(
            actor_id=admin.user.id,
            action="admin_policy_update",
            resource_id="system_policy:1",
            metadata_json=json.dumps(changes),
        )
    )
    db.commit()
    db.refresh(policy)
    return {
        "ai_enabled": policy.ai_enabled,
        "notifications_enabled": policy.notifications_enabled,
        "active_ml_version": policy.active_ml_version,
    }
