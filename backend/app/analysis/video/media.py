from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from app.core.config import BACKEND_DIR, Settings

PROJECT_ROOT = BACKEND_DIR.parent
SAFE_PROTOCOLS = "file"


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


def _terminate_process_tree(process: subprocess.Popen, environment: dict[str, str]) -> None:
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        taskkill = Path(system_root) / "System32" / "taskkill.exe" if system_root else None
        if taskkill is not None and taskkill.is_file():
            try:
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                    shell=False,
                    env=environment,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
        if process.poll() is None:
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError:
            if process.poll() is None:
                process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    for stream in (process.stdin, process.stdout, process.stderr):
        if stream is not None:
            stream.close()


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
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            env=environment,
            start_new_session=os.name != "nt",
            creationflags=creationflags,
        )
        try:
            stdout, stderr = process.communicate(input=stdin, timeout=bounded_timeout)
        except subprocess.TimeoutExpired as error:
            _terminate_process_tree(process, environment)
            raise MediaToolError(
                "media_timeout", "Video processing exceeded the time limit."
            ) from error
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    except MediaToolError:
        raise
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
