from __future__ import annotations

from app.core.config import Settings


def analyze_extracted_audio(extraction: dict, settings: Settings) -> dict:
    if not settings.enable_audio_analysis:
        if extraction["status"] == "no_audio_track":
            return {
                "status": "no_audio_track",
                "transcript": None,
                "language": None,
                "syntheticVoice": {"status": "not_evaluated", "finding": "not_evaluated"},
            }
        if extraction["status"] != "extracted":
            return {
                "status": "unavailable",
                "transcript": None,
                "language": None,
                "syntheticVoice": {"status": "not_evaluated", "finding": "not_evaluated"},
            }
        return {
            "status": "awaiting_phase_6",
            "transcript": None,
            "language": None,
            "syntheticVoice": {"status": "not_evaluated", "finding": "not_evaluated"},
        }
    return {
        "status": "unavailable",
        "transcript": None,
        "language": None,
        "syntheticVoice": {"status": "not_evaluated", "finding": "not_evaluated"},
    }
