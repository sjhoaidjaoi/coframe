"""Process liveness and real database readiness endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from coframe_backend import APP_VERSION
from coframe_backend.config import ConfigurationError
from coframe_backend.db.engine import create_database_engine, probe_database
from coframe_backend.middleware import request_id_context

router = APIRouter()
logger = logging.getLogger("coframe.health")


@router.get("/health", tags=["system"])
def health(request: Request) -> dict[str, str]:
    return {
        "name": request.app.state.settings.app_name,
        "version": APP_VERSION,
        "status": "alive",
    }


@router.get("/ready", tags=["system"])
def ready(request: Request) -> JSONResponse:
    try:
        engine = request.app.state.engine
        if engine is None:
            engine = create_database_engine(request.app.state.settings)
            request.app.state.engine = engine
            request.app.state.owns_engine = True
        info = probe_database(engine)
    except (ConfigurationError, SQLAlchemyError):
        logger.warning("database_readiness_failed")
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "unavailable",
                "request_id": request_id_context.get(),
            },
        )
    return JSONResponse(
        status_code=200,
        content={
            "status": "ready",
            "database": "available",
            "database_version": info.version,
            "database_name": info.database,
            "session_time_zone": info.session_time_zone,
        },
    )
