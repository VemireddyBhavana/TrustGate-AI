from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from app.analysis.video.media import SAFE_PROTOCOLS, MediaToolError, ffmpeg_path, run_media_command
from app.analysis.video.validation import audio_streams
from app.core.config import Settings


def extract_audio(
    source: Path, probe: dict, settings: Settings, *, deadline: float | None = None
) -> dict:
    if not audio_streams(probe):
        return {"status": "no_audio_track", "available": False, "path": None, "details": None}
    tool = ffmpeg_path(settings)
    if tool is None:
        return {
            "status": "unavailable",
            "available": False,
            "path": None,
            "details": {"reason": "media_tools_unavailable"},
        }
    output = source.parent / f".audio-{uuid4().hex}.wav"
    try:
        completed = run_media_command(
            tool,
            [
                "-hide_banner",
                "-nostdin",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                SAFE_PROTOCOLS,
                "-i",
                str(source),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-map",
                "0:a:0",
                "-c:a",
                "pcm_s16le",
                "-y",
                str(output),
            ],
            min(settings.video_process_timeout_seconds, 60),
            deadline=deadline,
        )
        if completed.returncode != 0 or not output.is_file():
            return {
                "status": "extraction_failed",
                "available": False,
                "path": None,
                "details": {"reason": "audio_decoder_failed"},
            }
        size = output.stat().st_size
        if size <= 44:
            output.unlink(missing_ok=True)
            return {
                "status": "extraction_failed",
                "available": False,
                "path": None,
                "details": {"reason": "empty_audio_output"},
            }
        return {
            "status": "extracted",
            "available": True,
            "path": output,
            "details": {"format": "wav", "sampleRate": 16000, "channels": 1, "sizeBytes": size},
        }
    except MediaToolError as error:
        output.unlink(missing_ok=True)
        return {
            "status": "extraction_failed",
            "available": False,
            "path": None,
            "details": {"reason": error.code},
        }
