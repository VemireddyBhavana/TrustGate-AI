from __future__ import annotations

import time
from pathlib import Path

from app.analysis.video.audio_adapter import analyze_extracted_audio
from app.analysis.video.audio_extraction import extract_audio
from app.analysis.video.deepfake_detection import evaluate_visual_model
from app.analysis.video.face_detection import detect_faces
from app.analysis.video.frame_extraction import extract_frames
from app.analysis.video.media import MediaToolError
from app.analysis.video.metadata import extract_metadata
from app.analysis.video.quality_analysis import analyze_quality
from app.core.config import Settings


def run_video_pipeline(
    source: Path,
    probe: dict,
    size_bytes: int,
    settings: Settings,
    audio_analyzer=None,
    *,
    deadline: float | None = None,
) -> dict:
    extraction = None
    try:
        metadata = extract_metadata(probe, size_bytes)
        _check_deadline(deadline)
        frame_result = extract_frames(
            source, metadata["durationSeconds"] or 0.0, settings, deadline=deadline
        )
        face_result = detect_faces(frame_result["frames"], settings.video_face_model_path)
        _check_deadline(deadline)
        quality = analyze_quality(frame_result["frames"], face_result)
        visual = evaluate_visual_model(settings.video_deepfake_model_path)
        _check_deadline(deadline)
        extraction = extract_audio(source, probe, settings, deadline=deadline)
        bounded_audio_analyzer = audio_analyzer
        if deadline is not None and deadline - time.monotonic() < 90:
            bounded_audio_analyzer = None
        audio = analyze_extracted_audio(extraction, settings, bounded_audio_analyzer)
        _check_deadline(deadline)

        frames = frame_result["frames"]
        frame_summary = [
            {
                "timestampSeconds": frame["timestampSeconds"],
                "width": frame["width"],
                "height": frame["height"],
            }
            for frame in frames
        ]
        face_summary = {
            "status": face_result["status"],
            "detector": face_result["detector"],
            "detectedFaceCount": face_result["detectedFaceCount"],
            "framesContainingFaces": face_result["framesContainingFaces"],
            "faceCoverageRatio": face_result["faceCoverageRatio"],
            "minimumFaceSize": face_result["minimumFaceSize"],
            "limitations": face_result["limitations"],
        }
        limitations = [
            "This pipeline processes media evidence; it does not verify identity.",
            "No manipulation indicators establish authenticity.",
            "Visual deepfake inference is experimental and may be unavailable.",
            "Face detections do not establish who appears in the recording.",
            *face_result["limitations"],
        ]
        return {
            "inputType": "video",
            "processingStatus": "completed",
            "metadata": metadata,
            "frameSampling": {
                "strategy": frame_result["strategy"],
                "requestedCount": frame_result["requestedCount"],
                "timestamps": frame_result["timestamps"],
                "extractedCount": frame_result["extractedCount"],
                "decodeFailures": frame_result["decodeFailures"],
                "coverage": frame_result["coverage"],
                "frames": frame_summary,
            },
            "faceDetection": face_summary,
            "videoQuality": quality,
            "visualAnalysis": visual,
            "audio": {
                "trackAvailable": extraction["available"]
                or extraction["status"] == "no_audio_track",
                "extractionStatus": extraction["status"],
                "extractionDetails": extraction["details"],
                "analysis": audio,
            },
            "securityFindings": {
                "scamIndicators": [],
                "financialIndicators": [],
                "credentialDisclosure": False,
            },
            "evidenceCoverage": {
                "frames": frame_result["coverage"],
                "faces": "usable" if face_result["faceCoverageRatio"] >= 0.5 else "limited",
                "audio": "available"
                if extraction["status"] == "extracted"
                else extraction["status"],
                "visualModel": visual["status"],
            },
            "limitations": list(dict.fromkeys(limitations)),
            "recommendedSafetyActions": [
                "Pause before sending money or sharing credentials.",
                "Verify the caller or sender through a trusted, previously established channel.",
                "Ask for a separate confirmation rather than relying on face or voice recognition.",
            ],
        }
    finally:
        if extraction and extraction.get("path") is not None:
            try:
                extraction["path"].unlink(missing_ok=True)
            except OSError:
                pass


def _check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise MediaToolError("media_timeout", "Video processing exceeded the time limit.")
