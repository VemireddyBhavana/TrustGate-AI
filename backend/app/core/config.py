import os
import re
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlsplit

from pydantic import Field, FilePath, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

BACKEND_DIR = Path(__file__).resolve().parents[2]
LOCAL_DATABASE_ENV = BACKEND_DIR.parent / ".local" / "mongo" / "client.env"
LOCAL_AUTH_DIR = Path(
    os.environ.get(
        "TRUSTGATE_AUTH_DIR", str(BACKEND_DIR.parent / ".local" / "auth")
    )
)
LOCAL_AUTH_ENV = LOCAL_AUTH_DIR / "runtime.env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(LOCAL_DATABASE_ENV, LOCAL_AUTH_ENV, BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        hide_input_in_errors=True,
        extra="forbid",
    )

    app_name: str = Field(default="TrustGate AI", min_length=1, max_length=80)
    app_env: Literal["development", "test"] = "development"
    api_version: Literal["v1"] = "v1"
    api_host: Literal["127.0.0.1"] = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1024, le=65535)
    mongodb_uri: SecretStr | None = None
    mongodb_database: str = Field(
        default="trustgate_ai_dev", pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,62}$"
    )
    mongodb_tls_ca_file: FilePath | None = None
    cors_allowed_origins: list[str] = Field(default_factory=list)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    enable_audio_analysis: bool = False
    audio_ffmpeg_path: FilePath | None = None
    audio_ffprobe_path: FilePath | None = None
    audio_speech_variant: Literal["base", "small"] = "small"
    audio_model_path: Path | None = None
    audio_scratch_path: Path = BACKEND_DIR.parent / ".local" / "audio-work"
    audio_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    audio_max_seconds: int = Field(default=60, ge=1, le=60)
    audio_scan_limit: int = Field(default=3, ge=1, le=20)
    ffmpeg_path: FilePath | None = None
    ffprobe_path: FilePath | None = None
    video_max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=65536, le=50 * 1024 * 1024)
    video_max_duration_seconds: float = Field(default=60, ge=1, le=60)
    video_max_width: int = Field(default=1920, ge=16, le=1920)
    video_max_height: int = Field(default=1080, ge=16, le=1080)
    video_max_sampled_frames: int = Field(default=32, ge=1, le=32)
    video_process_timeout_seconds: int = Field(default=120, ge=5, le=120)
    video_job_timeout_seconds: int = Field(default=120, ge=10, le=120)
    video_queue_seconds: int = Field(default=600, ge=60, le=1800)
    video_scan_limit: int = Field(default=8, ge=1, le=20)
    video_temp_dir: Path = BACKEND_DIR.parent / ".local" / "video-tmp"
    video_shared_storage: bool = False
    video_face_model_path: Path = (
        BACKEND_DIR.parent / ".local" / "video-models" / "face_detection_yunet_2023mar.onnx"
    )
    video_deepfake_model_path: Path = (
        BACKEND_DIR.parent / ".local" / "video-models" / "visual_deepfake.onnx"
    )
    enable_video_analysis: bool = False
    enable_deepfake_audio: bool = False
    enable_deepfake_video: bool = False
    trusted_contact_mode: Literal["disabled", "demo"] = "demo"
    public_app_url: str = "http://localhost:5173"
    enable_gemini: bool = False
    gemini_api_key: SecretStr | None = None
    gemini_model: str = Field(default="gemini-3.5-flash-lite", min_length=3, max_length=80)
    gemini_timeout_seconds: int = Field(default=12, ge=3, le=30)
    gemini_request_limit: int = Field(default=5, ge=1, le=30)
    payment_mode: Literal["simulation"] = "simulation"
    scam_model_path: Path = BACKEND_DIR.parent / ".local" / "scam-model" / "model.json"
    scam_scan_limit: int = Field(default=20, ge=1, le=60)
    scam_read_limit: int = Field(default=60, ge=1, le=180)
    finance_write_limit: int = Field(default=20, ge=2, le=60)
    finance_read_limit: int = Field(default=60, ge=6, le=180)
    finance_recent_recipient_days: int = Field(default=7, ge=1, le=90)
    finance_velocity_minutes: int = Field(default=10, ge=1, le=60)
    finance_velocity_count: int = Field(default=3, ge=2, le=30)
    finance_duplicate_minutes: int = Field(default=15, ge=1, le=120)
    auth_enabled: bool = False
    auth_provider: Literal["local", "firebase"] = "local"
    auth_jwt_secret: SecretStr | None = None
    auth_digest_secret: SecretStr | None = None
    firebase_project_id: str | None = Field(
        default=None, min_length=6, max_length=30, pattern=r"^[a-z0-9-]+$"
    )
    firebase_web_api_key: SecretStr | None = None
    firebase_web_app_id: str | None = Field(default=None, min_length=5, max_length=128)
    auth_issuer: str = Field(default="trustgate-ai", min_length=1, max_length=120)
    auth_audience: str = Field(default="trustgate-browser", min_length=1, max_length=120)
    auth_access_seconds: int = Field(default=600, ge=30, le=900)
    auth_session_seconds: int = Field(default=604800, ge=600, le=604800)
    auth_recent_seconds: int = Field(default=300, ge=30, le=300)
    auth_browser_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    auth_rate_window: int = Field(default=60, ge=10, le=600)
    auth_login_limit: int = Field(default=5, ge=1, le=50)
    auth_register_limit: int = Field(default=5, ge=1, le=50)
    auth_reauth_limit: int = Field(default=5, ge=1, le=50)
    auth_refresh_limit: int = Field(default=10, ge=1, le=100)
    auth_ip_limit: int = Field(default=20, ge=1, le=100)
    auth_email_limit: int = Field(default=3, ge=1, le=20)

    @field_validator("public_app_url")
    @classmethod
    def validate_public_app_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            parsed.scheme not in ({"http", "https"} if local else {"https"})
            or not parsed.hostname
            or (local and parsed.port is None)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Use a loopback URL or an HTTPS application origin.")
        return value.rstrip("/")

    @field_validator("gemini_model")
    @classmethod
    def validate_gemini_model(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,79}", value):
            raise ValueError("Use a valid Gemini model identifier.")
        return value

    @field_validator("mongodb_uri")
    @classmethod
    def validate_mongodb_uri(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        uri = urlsplit(value.get_secret_value())
        if uri.scheme not in {"mongodb", "mongodb+srv"} or not uri.hostname or uri.fragment:
            raise ValueError("Use a valid MongoDB URI.")
        if not uri.username or not uri.password:
            raise ValueError("MongoDB credentials are required.")
        allowed = {"authsource", "replicaset", "retrywrites", "tls"}
        for key, option in parse_qsl(uri.query, keep_blank_values=True):
            if key.lower() not in allowed or (key.lower() == "tls" and option.lower() != "true"):
                raise ValueError("Use only supported MongoDB options with TLS enabled.")
        return value

    @field_validator("cors_allowed_origins", "auth_browser_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
                or not parsed.port
                or parsed.username is not None
                or any(mark in origin for mark in ("*", "?", "#", "\\"))
                or parsed.path
            ):
                raise ValueError("CORS origins must be exact loopback origins with a port.")
        return origins

    @model_validator(mode="after")
    def validate_auth(self):
        if self.trusted_contact_mode == "demo" and self.app_env not in {"development", "test"}:
            raise ValueError(
                "The synthetic contact inbox is available only in development and tests."
            )
        if self.auth_enabled:
            keys = [self.auth_jwt_secret, self.auth_digest_secret]
            if any(key is None or len(key.get_secret_value().encode()) < 32 for key in keys):
                raise ValueError("Authentication requires two independent strong secrets.")
            if keys[0] == keys[1] or not self.auth_browser_origins:
                raise ValueError("Configure distinct authentication secrets and browser origins.")
            if self.auth_access_seconds >= self.auth_session_seconds:
                raise ValueError("The access lifetime must be shorter than the session lifetime.")
            if self.auth_provider == "firebase" and (
                not self.firebase_project_id
                or self.firebase_web_api_key is None
                or not self.firebase_web_app_id
            ):
                raise ValueError(
                    "Firebase authentication requires its project ID, Web API key, and Web App ID."
                )
        return self


def load_settings() -> Settings:
    try:
        return Settings()
    except (ValidationError, SettingsError):
        raise RuntimeError(
            "Invalid API configuration. Check backend/.env against its template."
        ) from None
