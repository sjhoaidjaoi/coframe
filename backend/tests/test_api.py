from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError
from starlette.requests import Request

from coframe_backend.config import Settings
from coframe_backend.main import create_app
from coframe_backend.media.api import _local_engine
from coframe_backend.media.errors import MediaError


def _settings(*, password: str | None = None) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        app_name="CoFrame Test API",
        db_password=SecretStr(password) if password else None,
    )


def test_health_is_independent_of_database() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/health", headers={"X-Request-ID": "synthetic-request-id"})

    assert response.status_code == 200
    assert response.json()["name"] == "CoFrame Test API"
    assert response.json()["status"] == "alive"
    assert response.headers["x-request-id"] == "synthetic-request-id"


def test_ready_returns_503_when_database_configuration_is_missing() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"
    assert "password" not in response.text.lower()


def test_ready_returns_503_when_database_fault_is_injected() -> None:
    class BrokenEngine:
        def connect(self) -> None:
            raise OperationalError("SELECT 1", {}, RuntimeError("synthetic outage"))

    app = create_app(_settings(password="synthetic-password"), BrokenEngine())  # type: ignore[arg-type]
    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"


def test_system_info_is_safe_and_versioned() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/v1/system/info")

    assert response.status_code == 200
    body = response.json()
    assert body["project_name"] == "同幕 CoFrame"
    assert body["phase"] == "Phase 02.1"
    assert body["api_version"] == "v1"
    assert body["contract_version"] == "coframe.contracts/v1"
    assert "path" not in response.text.lower()


def test_cors_uses_explicit_configured_origin() -> None:
    settings = _settings().model_copy(update={"cors_origins": "http://localhost:3000"})
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/health", headers={"Origin": "http://localhost:3000"})

    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_media_api_is_disabled_in_production() -> None:
    settings = _settings().model_copy(update={"app_env": "production"})
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/api/v1/media")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "MEDIA_API_DISABLED"


def test_media_api_reports_missing_database_configuration() -> None:
    app = create_app(_settings())
    with TestClient(app) as client:
        response = client.get("/api/v1/media")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MEDIA_DATABASE_UNAVAILABLE"


def test_media_api_rejects_non_loopback_clients() -> None:
    app = create_app(_settings())
    with TestClient(app):
        request = Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/api/v1/media",
                "headers": [],
                "client": ("203.0.113.7", 12345),
                "server": ("127.0.0.1", 8000),
                "scheme": "http",
                "app": app,
            }
        )

        with pytest.raises(MediaError) as caught:
            _local_engine(request)

    assert caught.value.code == "MEDIA_API_LOCAL_ONLY"
