from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from pydantic import Field, FilePath, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import BACKEND_DIR

WORKER_ENV = BACKEND_DIR.parent / ".local" / "video-worker" / "worker.env"


class VideoWorkerSettings(BaseSettings):
    """Worker-only settings. This model never reads the API or authentication env files."""

    model_config = SettingsConfigDict(
        env_file=WORKER_ENV,
        env_prefix="TRUSTGATE_VIDEO_WORKER_",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        hide_input_in_errors=True,
        extra="forbid",
    )

    mongodb_uri: SecretStr
    mongodb_database: str = Field(
        default="trustgate_ai_dev", pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,62}$"
    )
    mongodb_tls_ca_file: FilePath
    video_temp_dir: Path = BACKEND_DIR.parent / ".local" / "video-tmp"
    video_shared_storage: bool = False
    video_max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=65536, le=50 * 1024 * 1024)
    video_max_duration_seconds: float = Field(default=60, ge=1, le=60)
    video_max_width: int = Field(default=1920, ge=16, le=1920)
    video_max_height: int = Field(default=1080, ge=16, le=1080)
    video_max_sampled_frames: int = Field(default=32, ge=1, le=32)
    video_process_timeout_seconds: int = Field(default=30, ge=1, le=120)
    video_job_timeout_seconds: int = Field(default=120, ge=10, le=120)
    video_poll_interval_seconds: float = Field(default=1, ge=0.2, le=5)
    video_lease_grace_seconds: int = Field(default=60, ge=10, le=120)
    ffmpeg_path: FilePath | None = None
    ffprobe_path: FilePath | None = None
    video_face_model_path: Path = (
        BACKEND_DIR.parent / ".local" / "video-models" / "face_detection_yunet_2023mar.onnx"
    )
    video_deepfake_model_path: Path = (
        BACKEND_DIR.parent / ".local" / "video-models" / "visual_deepfake.onnx"
    )
    scam_model_path: Path = BACKEND_DIR.parent / ".local" / "scam-model" / "model.json"
    enable_audio_analysis: bool = False
    audio_ffmpeg_path: FilePath | None = None
    audio_ffprobe_path: FilePath | None = None
    audio_speech_variant: str = "small"
    audio_model_path: Path | None = None
    audio_scratch_path: Path = BACKEND_DIR.parent / ".local" / "video-tmp" / "audio-work"
    audio_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    audio_max_seconds: int = Field(default=60, ge=1, le=60)

    @field_validator("mongodb_uri")
    @classmethod
    def validate_mongodb_uri(cls, value: SecretStr) -> SecretStr:
        uri = urlsplit(value.get_secret_value())
        if (
            uri.scheme != "mongodb"
            or not uri.hostname
            or not uri.username
            or not uri.password
            or uri.fragment
        ):
            raise ValueError("The video worker requires an authenticated MongoDB URI.")
        allowed = {"authsource", "replicaset", "retrywrites", "tls"}
        for key, option in parse_qsl(uri.query, keep_blank_values=True):
            if key.lower() not in allowed or (key.lower() == "tls" and option.lower() != "true"):
                raise ValueError("The video worker MongoDB URI has unsupported options.")
        return value
