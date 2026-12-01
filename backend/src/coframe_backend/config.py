"""Environment-backed application configuration."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

_REPO_ROOT = Path(__file__).resolve().parents[3]


class ConfigurationError(RuntimeError):
    """Raised when required runtime configuration is absent or invalid."""


class Settings(BaseSettings):
    """Validated runtime settings loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(
        env_file=os.getenv("COFRAME_ENV_FILE", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_name: str = "CoFrame API"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = "INFO"

    db_host: str = "127.0.0.1"
    db_port: int = Field(default=3306, ge=1, le=65535)
    db_name: str = "coframe_dev"
    db_user: str = "coframe_app"
    db_password: SecretStr | None = None
    db_pool_size: int = Field(default=5, ge=1, le=32)
    db_pool_recycle: int = Field(default=1800, ge=60)
    db_connect_timeout: int = Field(default=5, ge=1, le=30)

    cors_origins: str = ""
    media_root: Path = Path("./media_data")
    media_test_root: Path = Path("./media_data_test")
    media_quota_gib: int = Field(default=20, ge=1)
    media_min_free_gib: int = Field(default=10, ge=1)
    ffmpeg_path: Path = Path("./.tools/ffmpeg/9.1/bin/ffmpeg.exe")
    ffprobe_path: Path = Path("./.tools/ffmpeg/9.1/bin/ffprobe.exe")
    worker_id: str = ""
    worker_poll_interval: float = Field(default=5.0, ge=0.1, le=300)

    @field_validator("app_env")
    @classmethod
    def validate_environment_name(cls, value: str) -> str:
        normalized = value.strip().lower()
        allowed = {"development", "test", "production"}
        if normalized not in allowed:
            raise ValueError(f"APP_ENV must be one of {sorted(allowed)}")
        return normalized

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}")
        return normalized

    @field_validator("media_root", "media_test_root", "ffmpeg_path", "ffprobe_path")
    @classmethod
    def resolve_project_path(cls, value: Path) -> Path:
        """Resolve relative operational paths against the repository root."""

        return value.resolve() if value.is_absolute() else (_REPO_ROOT / value).resolve()

    @property
    def database_url(self) -> URL:
        """Build a SQLAlchemy URL without exposing the password in its string form."""

        if self.db_password is None or not self.db_password.get_secret_value():
            raise ConfigurationError("DB_PASSWORD is required for database-backed operations")
        return URL.create(
            drivername="mysql+pymysql",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"charset": "utf8mb4"},
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def environment_media_root(self) -> Path:
        """Use a physically separate media root for the test database environment."""

        return self.media_test_root if self.app_env == "test" else self.media_root


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
