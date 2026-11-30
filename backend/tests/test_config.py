from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import SecretStr

from coframe_backend.config import ConfigurationError, Settings


def test_settings_loads_explicit_values() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        db_host="localhost",
        db_port=3306,
        db_name="coframe_test",
        db_user="coframe_test_app",
        db_password=SecretStr("not-a-real-password"),
        media_root=Path("./synthetic-media"),
    )

    assert settings.database_url.database == "coframe_test"
    assert settings.database_url.username == "coframe_test_app"
    assert settings.cors_origin_list == []


def test_password_is_never_rendered() -> None:
    password = "phase01-secret-sentinel"
    settings = Settings(
        _env_file=None,
        app_env="test",
        db_password=SecretStr(password),
    )

    assert password not in repr(settings)
    assert password not in str(settings.database_url)


def test_missing_database_password_is_explicit() -> None:
    settings = Settings(_env_file=None, app_env="test", db_password=None)

    with pytest.raises(ConfigurationError, match="DB_PASSWORD"):
        _ = settings.database_url


def test_environment_name_is_validated() -> None:
    with pytest.raises(ValueError, match="APP_ENV"):
        Settings(_env_file=None, app_env="unexpected")
