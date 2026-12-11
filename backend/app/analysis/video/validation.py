from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.analysis.video.media import MediaToolError, ffprobe_path, probe_media
from app.core.config import Settings

ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm", ".avi", ".mkv"}
ALLOWED_MIME = {
    "video/mp4",
    "video/quicktime",
    "video/webm",
    "video/x-msvideo",
    "video/avi",
    "video/x-matroska",
    "application/octet-stream",
}
ALLOWED_FORMAT_TOKENS = {
    "mp4",
    "mov",
    "matroska",
    "webm",
    "avi",
    "ismv",
}
ALLOWED_VIDEO_CODECS = {"h264", "hevc", "mpeg4", "vp8", "vp9", "av1", "mjpeg"}
UNSAFE_NAME = re.compile(r"[\\/]|\.\.")


class VideoRejected(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ValidatedVideo:
    path: Path
    declared_name: str
    declared_type: str
    size_bytes: int
    probe: dict


def client_name(filename: str | None) -> str:
    raw = (filename or "upload").replace("\x00", "")
    if UNSAFE_NAME.search(raw) or len(raw) > 180:
        return "upload"
    return Path(raw).name or "upload"


def parse_float(value) -> float | None:
    if value in (None, "", "N/A", "nan"):
        return None
    try:
        number = (
            float(str(value).split("/")[0]) if isinstance(value, str) and "/" not in value else None
        )
        if isinstance(value, str) and "/" in value:
            left, right = value.split("/", 1)
            number = float(left) / float(right) if float(right) else None
        elif number is None:
            number = float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return number if number == number and number not in {float("inf"), float("-inf")} else None


def parse_int(value) -> int | None:
    number = parse_float(value)
    if number is None:
        return None
    return int(number)


def video_streams(probe: dict) -> list[dict]:
    return [stream for stream in probe.get("streams") or [] if stream.get("codec_type") == "video"]


def audio_streams(probe: dict) -> list[dict]:
    return [stream for stream in probe.get("streams") or [] if stream.get("codec_type") == "audio"]


def rotation_degrees(stream: dict) -> int | None:
    tags = stream.get("tags") if isinstance(stream.get("tags"), dict) else {}
    rotate = parse_float(tags.get("rotate"))
    if rotate is not None:
        return int(rotate) % 360
    for side in stream.get("side_data_list") or []:
        if isinstance(side, dict) and "rotation" in side:
            value = parse_float(side.get("rotation"))
            if value is not None:
                return int(value) % 360
    return None


def validate_upload_headers(
    filename: str | None, content_type: str | None, size: int, settings: Settings
) -> str:
    name = client_name(filename)
    suffix = Path(name).suffix.lower()
    declared = (content_type or "").partition(";")[0].strip().lower()
    if size <= 0:
        raise VideoRejected("empty_video", "The uploaded file is empty.")
    if size > settings.video_max_upload_bytes:
        raise VideoRejected("video_too_large", "The video exceeds the 25 MB upload limit.")
    if suffix not in ALLOWED_EXTENSIONS:
        raise VideoRejected("unsupported_video", "Use MP4, MOV, WebM, AVI, or MKV.")
    if declared and declared not in ALLOWED_MIME:
        raise VideoRejected(
            "unsupported_video", "The declared file type is not a supported video type."
        )
    return name


def validate_probed_video(probe: dict, size: int, settings: Settings) -> dict:
    fmt = probe.get("format") if isinstance(probe.get("format"), dict) else {}
    videos = video_streams(probe)
    if not videos:
        raise VideoRejected("unsupported_video", "No video stream was found in the file.")
    if len(videos) > 2 or len(probe.get("streams") or []) > 6:
        raise VideoRejected("unsupported_video", "The file has an unsupported stream structure.")
    names = {
        token.strip().lower()
        for token in str(fmt.get("format_name") or "").split(",")
        if token.strip()
    }
    if names and names.isdisjoint(ALLOWED_FORMAT_TOKENS):
        raise VideoRejected("unsupported_video", "The container format is not supported.")
    stream = videos[0]
    codec = str(stream.get("codec_name") or "").lower()
    if codec not in ALLOWED_VIDEO_CODECS:
        raise VideoRejected("unsupported_video", "The video codec is not supported.")
    width = parse_int(stream.get("width"))
    height = parse_int(stream.get("height"))
    duration = parse_float(stream.get("duration")) or parse_float(fmt.get("duration"))
    if width is None or height is None or width < 16 or height < 16:
        raise VideoRejected("unreadable_video", "The video resolution could not be measured.")
    if width > settings.video_max_width or height > settings.video_max_height:
        raise VideoRejected("video_resolution_exceeded", "The video exceeds 1920×1080.")
    if duration is None:
        raise VideoRejected("unreadable_video", "The video duration could not be measured.")
    if duration <= 0:
        raise VideoRejected("unreadable_video", "The video duration is invalid.")
    if duration > settings.video_max_duration_seconds + 0.05:
        raise VideoRejected("video_too_long", "The video exceeds the 60 second limit.")
    reported_size = parse_int(fmt.get("size"))
    if reported_size is not None and reported_size > settings.video_max_upload_bytes:
        raise VideoRejected("video_too_large", "The video exceeds the 25 MB upload limit.")
    if size > settings.video_max_upload_bytes:
        raise VideoRejected("video_too_large", "The video exceeds the 25 MB upload limit.")
    return stream


def inspect_video_file(
    path: Path,
    settings: Settings,
    *,
    filename: str | None,
    content_type: str | None,
    deadline: float | None = None,
) -> ValidatedVideo:
    size = path.stat().st_size
    declared_name = validate_upload_headers(filename, content_type, size, settings)
    probe = ffprobe_path(settings)
    if probe is None:
        raise VideoRejected("media_tools_unavailable", "Video processing tools are unavailable.")
    try:
        payload = probe_media(
            probe, path, settings.video_process_timeout_seconds, deadline=deadline
        )
    except MediaToolError as error:
        raise VideoRejected(error.code, error.message) from error
    validate_probed_video(payload, size, settings)
    return ValidatedVideo(
        path, declared_name, (content_type or "").partition(";")[0].strip().lower(), size, payload
    )
