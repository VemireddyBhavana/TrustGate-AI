from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from app.core.config import BACKEND_DIR, Settings

PROJECT_ROOT = BACKEND_DIR.parent
SAFE_PROTOCOLS = "file,data"


class MediaToolError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _local_bin(name: str) -> Path | None:
    windows = PROJECT_ROOT / ".local" / "ffmpeg" / "bin" / f"{name}.exe"
    posix = PROJECT_ROOT / ".local" / "ffmpeg" / "bin" / name
    for candidate in (windows, posix):
        if candidate.is_file():
            return candidate
    nested = list((PROJECT_ROOT / ".local" / "ffmpeg").glob(f"**/bin/{name}.exe"))
    nested += list((PROJECT_ROOT / ".local" / "ffmpeg").glob(f"**/bin/{name}"))
    return nested[0] if nested else None


def resolve_tool(configured: Path | None, name: str) -> Path | None:
    if configured is not None and configured.is_file():
        return configured
    local = _local_bin(name)
    if local is not None:
        return local
    found = shutil.which(name)
    return Path(found) if found else None


def ffmpeg_path(settings: Settings) -> Path | None:
    return resolve_tool(settings.ffmpeg_path, "ffmpeg")


def ffprobe_path(settings: Settings) -> Path | None:
    return resolve_tool(settings.ffprobe_path, "ffprobe")


def run_media_command(
    executable: Path,
    arguments: list[str],
    timeout: int,
    *,
    stdin: bytes | None = None,
    deadline: float | None = None,
) -> subprocess.CompletedProcess[bytes]:
    if not executable.is_file():
        raise MediaToolError("media_tools_unavailable", "Video processing tools are unavailable.")
    command = [str(executable), *arguments]
    environment = {
        key: os.environ[key]
        for key in ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP")
        if key in os.environ
    }
    bounded_timeout = timeout
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise MediaToolError("media_timeout", "Video processing exceeded the time limit.")
        bounded_timeout = min(timeout, remaining)
    try:
        return subprocess.run(
            command,
            input=stdin,
            capture_output=True,
            timeout=bounded_timeout,
            check=False,
            shell=False,
            env=environment,
        )
    except subprocess.TimeoutExpired as error:
        raise MediaToolError(
            "media_timeout", "Video processing exceeded the time limit."
        ) from error
    except OSError as error:
        raise MediaToolError(
            "media_tools_unavailable", "Video processing tools are unavailable."
        ) from error


def probe_media(probe: Path, source: Path, timeout: int, *, deadline: float | None = None) -> dict:
    completed = run_media_command(
        probe,
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            SAFE_PROTOCOLS,
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(source),
        ],
        timeout,
        deadline=deadline,
    )
    if completed.returncode != 0:
        raise MediaToolError("unreadable_video", "The file could not be read as a supported video.")
    try:
        payload = json.loads(completed.stdout.decode("utf-8") or "{}")
    except json.JSONDecodeError as error:
        raise MediaToolError(
            "unreadable_video", "The file could not be read as a supported video."
        ) from error
    if not isinstance(payload, dict):
        raise MediaToolError("unreadable_video", "The file could not be read as a supported video.")
    return payload
