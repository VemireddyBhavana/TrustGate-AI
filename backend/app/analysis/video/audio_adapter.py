from __future__ import annotations

from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from app.analysis.audio.media import AudioFailure
from app.analysis.video.storage import ensure_video_directory
from app.core.config import Settings
from app.schemas.audio import AnalysisOptions


def analyze_extracted_audio(extraction: dict, settings: Settings, analyzer=None) -> dict:
    base = {
        "transcript": None,
        "language": None,
        "syntheticVoice": {"status": "not_evaluated", "finding": "not_evaluated"},
    }
    if extraction["status"] == "no_audio_track":
        return {"status": "no_audio_track", **base}
    if extraction["status"] != "extracted":
        return {"status": "unavailable", **base}
    if analyzer is None or not settings.enable_audio_analysis:
        return {"status": "unavailable", **base, "reason": "audio_analysis_unavailable"}
    availability = analyzer.availability()
    if availability["status"] != "available":
        return {"status": "unavailable", **base, "reason": "audio_analysis_unavailable"}
    try:
        with TemporaryDirectory(prefix="video-audio-", dir=analyzer.workspace) as directory:
            if getattr(settings, "video_shared_storage", False):
                ensure_video_directory(Path(directory), shared_group=True)
            local = Path(directory) / "extracted.wav"
            copyfile(extraction["path"], local)
            result = analyzer.analyze_audio_file(local, AnalysisOptions())
        saved = result.model_dump()
        return {
            "status": "available"
            if result.transcription.status == "available"
            else result.transcription.status,
            "transcript": result.transcription.transcript,
            "language": result.transcription.language,
            "syntheticVoice": {"status": "not_evaluated", "finding": "not_evaluated"},
            **saved,
        }
    except (AudioFailure, OSError, RuntimeError, ValueError):
        return {"status": "unavailable", **base, "reason": "audio_analysis_unavailable"}
