"""FastAPI application factory and Uvicorn entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine

from coframe_backend import APP_VERSION
from coframe_backend.alignment.api import router as alignment_router
from coframe_backend.analysis.api import router as analysis_router
from coframe_backend.api.health import router as health_router
from coframe_backend.api.system import router as system_router
from coframe_backend.autoedit.api import router as auto_edit_router
from coframe_backend.config import Settings, get_settings
from coframe_backend.errors import AppError, error_payload
from coframe_backend.eventgraph.api import router as eventgraph_router
from coframe_backend.logging_config import configure_logging
from coframe_backend.media.api import router as media_router
from coframe_backend.media.render_api import router as render_router
from coframe_backend.media.task_api import router as task_router
from coframe_backend.middleware import RequestContextMiddleware, request_id_context
from coframe_backend.storyopt.api import router as storyopt_router
from coframe_backend.storyrender.api import router as story_render_router

logger = logging.getLogger("coframe.app")


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = engine
        app.state.owns_engine = False
        app.state.settings = resolved_settings
        logger.info("application_started", extra={"request_id": None})
        try:
            yield
        finally:
            if app.state.owns_engine and app.state.engine is not None:
                app.state.engine.dispose()
            logger.info("application_stopped")

    app = FastAPI(
        title="同幕 CoFrame API",
        version=APP_VERSION,
        description="Phase 02.3 local media, edit validation, render, and traceability foundation.",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    if resolved_settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origin_list,
            allow_credentials=False,
            allow_methods=["GET"],
            allow_headers=["X-Request-ID", "Content-Type"],
        )

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        payload = error_payload(exc.code, exc.message, request_id_context.get())
        if exc.details is not None:
            payload["error"]["details"] = exc.details
        return JSONResponse(
            status_code=exc.status_code,
            content=payload,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_payload(
                "VALIDATION_ERROR",
                f"Request validation failed ({len(exc.errors())} issue(s))",
                request_id_context.get(),
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_application_error", extra={"error_type": type(exc).__name__})
        return JSONResponse(
            status_code=500,
            content=error_payload(
                "INTERNAL_ERROR",
                "An unexpected application error occurred",
                request_id_context.get(),
            ),
        )

    app.include_router(health_router)
    app.include_router(system_router)
    app.include_router(media_router)
    app.include_router(render_router)
    app.include_router(task_router)
    app.include_router(analysis_router)
    app.include_router(auto_edit_router)
    app.include_router(alignment_router)
    app.include_router(eventgraph_router)
    app.include_router(storyopt_router)
    app.include_router(story_render_router)
    return app


app = create_app()


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "coframe_backend.main:app",
        host=settings.app_host,
        port=settings.app_port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    run()
