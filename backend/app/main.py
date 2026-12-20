"""StockDost FastAPI Modular Monolith Entrypoint."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import Base, engine
from app.core.errors import ApiError, api_error_handler, validation_error_handler
from app.modules.admin import router as _admin_module  # noqa: F401
from app.modules.admin.router import admin_router
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.auth.router import auth_router, me_router
from app.modules.behavior_ml.router import behavior_router
from app.modules.coaching import models as _coaching_models  # noqa: F401
from app.modules.coaching.router import coaching_router
from app.modules.market import models as _market_models  # noqa: F401
from app.modules.market import news as _market_news  # noqa: F401
from app.modules.market.fixture_importer import import_fixture_file
from app.modules.market.news import import_news_file
from app.modules.market.router import market_router
from app.modules.notify import models as _notify_models  # noqa: F401
from app.modules.notify.router import notify_router
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.portfolio.router import portfolio_router
from app.modules.replay import models as _replay_models  # noqa: F401
from app.modules.replay.router import replay_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        import_fixture_file(db)
        import_news_file(db)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="StockDost AI Investment Behavioral Coaching & Portfolio Simulation API",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)

    prefix = settings.api_v1_prefix
    app.include_router(auth_router, prefix=prefix)
    app.include_router(me_router, prefix=prefix)
    app.include_router(behavior_router, prefix=prefix)
    app.include_router(market_router, prefix=prefix)
    app.include_router(portfolio_router, prefix=prefix)
    app.include_router(notify_router, prefix=prefix)
    app.include_router(coaching_router, prefix=prefix)
    app.include_router(replay_router, prefix=prefix)
    app.include_router(admin_router, prefix=prefix)

    @app.get(f"{prefix}/health/live", tags=["health"])
    def health_live() -> dict[str, str]:
        return {"status": "alive"}

    @app.get(f"{prefix}/health/ready", tags=["health"])
    def health_ready() -> dict[str, str]:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}

    return app


app = create_app()
