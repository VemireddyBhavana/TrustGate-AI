from __future__ import annotations

from pathlib import Path

import numpy as np

from app.analysis.video.media import SAFE_PROTOCOLS, MediaToolError, ffmpeg_path, run_media_command
from app.analysis.video.validation import parse_float
from app.core.config import Settings

try:
    import cv2
except ImportError:  # pragma: no cover - environment without OpenCV
    cv2 = None


def sample_timestamps(duration: float, requested: int) -> list[float]:
    count = max(1, min(requested, 32))
    if duration <= 0:
        return [0.0]
    if duration < 0.08:
        return [0.0]
    if count == 1:
        return [min(duration / 2, max(duration - 0.01, 0))]
    usable = max(duration - 0.04, 0)
    return [round(usable * index / (count - 1), 4) for index in range(count)]


def _decode_png(data: bytes):
    if cv2 is None:
        raise MediaToolError("media_tools_unavailable", "OpenCV is unavailable.")
    array = np.frombuffer(data, dtype=np.uint8)
    frame = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if frame is None:
        return None
    return frame


def extract_frames(
    source: Path, duration: float, settings: Settings, *, deadline: float | None = None
) -> dict:
    tool = ffmpeg_path(settings)
    if tool is None:
        raise MediaToolError("media_tools_unavailable", "Video processing tools are unavailable.")
    requested = settings.video_max_sampled_frames
    timestamps = sample_timestamps(duration, requested)
    frames = []
    failures = 0
    for stamp in timestamps:
        completed = run_media_command(
            tool,
            [
                "-hide_banner",
                "-nostdin",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                SAFE_PROTOCOLS,
                "-ss",
                f"{stamp:.4f}",
                "-i",
                str(source),
                "-frames:v",
                "1",
                "-f",
                "image2pipe",
                "-vcodec",
                "png",
                "pipe:1",
            ],
            min(settings.video_process_timeout_seconds, 20),
            deadline=deadline,
        )
        if completed.returncode != 0 or not completed.stdout:
            failures += 1
            continue
        image = _decode_png(completed.stdout)
        if image is None:
            failures += 1
            continue
        frames.append(
            {
                "timestampSeconds": stamp,
                "image": image,
                "width": int(image.shape[1]),
                "height": int(image.shape[0]),
            }
        )
    measured_duration = parse_float(duration)
    coverage = "limited"
    if frames and measured_duration is not None and measured_duration <= 2 and len(frames) >= 1:
        coverage = "sampled"
    elif frames:
        coverage = "sampled"
    return {
        "strategy": "uniform_timestamp",
        "requestedCount": requested,
        "timestamps": timestamps,
        "frames": frames,
        "extractedCount": len(frames),
        "decodeFailures": failures,
        "coverage": coverage if frames else "unavailable",
    }
