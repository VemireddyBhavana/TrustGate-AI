from __future__ import annotations

from pathlib import Path


def evaluate_visual_model(model_path: Path) -> dict:
    if not model_path.is_file():
        return {
            "status": "unavailable",
            "reason": "visual_model_not_configured",
            "message": "No validated visual deepfake model is configured.",
            "model": None,
            "framePredictions": [],
            "aggregation": None,
            "finding": "not_evaluated",
        }
    return {
        "status": "blocked",
        "reason": "model_not_validated",
        "message": "A visual model exists but has not been validated for this pipeline.",
        "model": None,
        "framePredictions": [],
        "aggregation": None,
        "finding": "not_evaluated",
    }
