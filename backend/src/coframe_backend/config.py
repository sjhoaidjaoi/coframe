"""Environment-backed application configuration."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

PROJECT_ROOT = Path(__file__).resolve().parents[3]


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
    db_read_timeout: int = Field(default=60, ge=1, le=300)

    cors_origins: str = ""
    media_root: Path = Path("./media_data")
    media_test_root: Path = Path("./media_data_test")
    media_quota_gib: int = Field(default=20, ge=1)
    media_min_free_gib: int = Field(default=10, ge=1)
    media_scope_code: str = ""
    media_retention_policy: str = "INTERNAL_30D_AFTER_PROJECT_OR_REVOCATION"
    media_max_file_bytes: int = Field(default=2 * 1024**3, ge=1)
    media_max_duration_us: int = Field(default=4 * 60 * 60 * 1_000_000, ge=1)
    media_probe_timeout_seconds: int = Field(default=30, ge=1, le=300)
    media_decode_timeout_seconds: int = Field(default=300, ge=1, le=3600)
    media_max_tool_output_bytes: int = Field(default=16 * 1024**2, ge=1024)
    media_max_frame_samples: int = Field(default=20_000, ge=3, le=100_000)
    media_chunk_size_bytes: int = Field(default=1024**2, ge=64 * 1024)
    media_max_edit_clips: int = Field(default=100, ge=1, le=100)
    media_max_render_frames: int = Field(default=100_000, ge=1, le=1_000_000)
    media_max_render_duration_us: int = Field(
        default=30 * 60 * 1_000_000,
        ge=1_000_000,
        le=4 * 60 * 60 * 1_000_000,
    )
    media_max_plan_bytes: int = Field(default=2 * 1024**2, ge=1024)
    media_render_timeout_seconds: int = Field(default=1800, ge=30, le=7200)
    derivative_test_api_enabled: bool = False
    render_test_api_enabled: bool = False
    media_authorization_manifest: Path | None = None
    media_api_enabled: bool = True
    ffmpeg_path: Path = Path("./.tools/ffmpeg/9.1/bin/ffmpeg.exe")
    ffprobe_path: Path = Path("./.tools/ffmpeg/9.1/bin/ffprobe.exe")
    worker_id: str = ""
    worker_poll_interval: float = Field(default=5.0, ge=0.1, le=300)
    media_task_api_enabled: bool = False
    media_task_worker_enabled: bool = False
    media_task_inbox: Path | None = None
    media_task_capacity: int = Field(default=100, ge=1, le=1000)
    media_task_lease_seconds: int = Field(default=30, ge=5, le=300)
    media_task_timeout_seconds: int = Field(default=1800, ge=1, le=7200)
    media_task_threads: int = Field(default=2, ge=1, le=4)
    media_task_max_sources: int = Field(default=16, ge=1, le=32)
    analysis_enabled: bool = False
    analysis_api_enabled: bool = False
    analysis_authorization_manifest: Path | None = None
    analysis_model_root: Path = Path("./.tools/phase-03-5-cosense/models")
    analysis_max_keyframes: int = Field(default=200, ge=1, le=500)
    analysis_max_windows: int = Field(default=20_000, ge=1, le=100_000)
    analysis_max_semantic_items: int = Field(default=2_000, ge=1, le=10_000)
    analysis_bundle_max_records: int = Field(default=100_000, ge=1, le=1_000_000)
    alignment_enabled: bool = False
    alignment_api_enabled: bool = False
    eventgraph_enabled: bool = False
    eventgraph_api_enabled: bool = False
    storyopt_enabled: bool = False
    storyopt_api_enabled: bool = False
    storyopt_music_manifest: Path | None = None
    story_render_enabled: bool = False
    story_render_api_enabled: bool = False
    auto_edit_enabled: bool = False
    auto_edit_api_enabled: bool = False
    story_render_font: Path | None = None
    story_render_font_license: str = ""
    analysis_max_artifact_bytes: int = Field(
        default=64 * 1024**2,
        ge=1024,
        le=1024**3,
    )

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

    @field_validator(
        "media_root",
        "media_test_root",
        "ffmpeg_path",
        "ffprobe_path",
        "analysis_model_root",
    )
    @classmethod
    def resolve_project_path(cls, value: Path) -> Path:
        """Resolve relative operational paths against the repository root."""

        return value.resolve() if value.is_absolute() else (PROJECT_ROOT / value).resolve()

    @field_validator(
        "media_authorization_manifest",
        "media_task_inbox",
        "analysis_authorization_manifest",
        "storyopt_music_manifest",
        "story_render_font",
        mode="before",
    )
    @classmethod
    def resolve_optional_project_path(cls, value: object) -> Path | None:
        """Resolve the optional authorization manifest against the repository root."""

        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        path = Path(str(value))
        return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()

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

    @property
    def resolved_media_scope_code(self) -> str:
        """Return the restricted local media namespace for the current environment."""

        configured = self.media_scope_code.strip()
        return configured or f"local-{self.app_env}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
