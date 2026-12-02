from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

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
    assert settings.media_root.is_absolute()
    assert settings.media_test_root.is_absolute()
    assert settings.environment_media_root == settings.media_test_root
    assert settings.resolved_media_scope_code == "local-test"
    assert settings.media_retention_policy == "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION"
    assert settings.media_api_enabled is True


def test_media_and_tool_paths_are_independent_of_working_directory() -> None:
    settings = Settings(
        _env_file=None,
        app_env="development",
        media_root=Path("./synthetic-dev-media"),
        media_test_root=Path("./synthetic-test-media"),
        media_authorization_manifest=Path("./synthetic-authorization.json"),
        ffmpeg_path=Path("./synthetic-tools/ffmpeg.exe"),
        ffprobe_path=Path("./synthetic-tools/ffprobe.exe"),
    )

    assert settings.media_root.is_absolute()
    assert settings.media_test_root.is_absolute()
    assert settings.ffmpeg_path.is_absolute()
    assert settings.ffprobe_path.is_absolute()
    assert settings.media_authorization_manifest is not None
    assert settings.media_authorization_manifest.is_absolute()
    assert settings.environment_media_root == settings.media_root
    assert settings.media_root != settings.media_test_root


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


def test_dotenv_and_sqlalchemy_url_preserve_special_characters() -> None:
    password = "Synthetic!A#b$c%d^e&f*g(h)i-j_k=l+m@:/?&=%+"
    with TemporaryDirectory() as directory:
        env_file = Path(directory) / ".env"
        env_file.write_text(
            "\n".join(
                [
                    "APP_ENV=test",
                    "DB_HOST=127.0.0.1",
                    "DB_PORT=3306",
                    "DB_NAME=coframe_test",
                    "DB_USER=coframe_test_app",
                    f"DB_PASSWORD={password}",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        settings = Settings(_env_file=env_file)

    assert settings.db_password is not None
    assert settings.db_password.get_secret_value() == password
    assert settings.database_url.password == password
    assert password not in str(settings.database_url)
    assert password not in repr(settings)
