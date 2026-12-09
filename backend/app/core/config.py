from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlsplit

from pydantic import Field, FilePath, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

BACKEND_DIR = Path(__file__).resolve().parents[2]
LOCAL_DATABASE_ENV = BACKEND_DIR.parent / ".local" / "mongo" / "client.env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(LOCAL_DATABASE_ENV, BACKEND_DIR / ".env"),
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
    enable_video_analysis: bool = False
    enable_deepfake_audio: bool = False
    enable_deepfake_video: bool = False
    enable_live_email: bool = False
    payment_mode: Literal["simulation"] = "simulation"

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

    @field_validator("cors_allowed_origins")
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


def load_settings() -> Settings:
    try:
        return Settings()
    except (ValidationError, SettingsError):
        raise RuntimeError(
            "Invalid API configuration. Check backend/.env against its template."
        ) from None
