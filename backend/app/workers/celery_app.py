"""Celery worker & beat task definitions for Redis-backed async execution (SRS §2.1)."""

from __future__ import annotations

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.modules.notify.service import run_daily_checkins

try:
    from celery import Celery  # type: ignore

    settings = get_settings()
    celery_app = Celery("stockdost", broker=settings.redis_url, backend=settings.redis_url)
    celery_app.conf.timezone = "UTC"
    celery_app.conf.beat_schedule = {
        "daily-checkins-every-15m": {
            "task": "stockdost.run_daily_checkins",
            "schedule": 900.0,
        }
    }

    @celery_app.task(name="stockdost.run_daily_checkins", bind=True, max_retries=3)
    def task_run_daily_checkins(self) -> dict[str, int]:
        db = SessionLocal()
        try:
            return run_daily_checkins(db)
        finally:
            db.close()

except ImportError:
    celery_app = None
