from __future__ import annotations

import tempfile
from pathlib import Path

from anyio import WouldBlock, to_thread
from fastapi import APIRouter, File, Request, UploadFile

from app.analysis.video.pipeline import run_video_pipeline
from app.analysis.video.validation import VideoRejected, inspect_video_file
from app.api.dependencies import Owner, WritableOwner, correlation
from app.api.routes.messages import Messages
from app.core.errors import ApiError
from app.db.messages import IncidentEvidence
from app.services.messages import public_incident

router = APIRouter(tags=["video analysis"])


@router.post("/analysis/video", status_code=201)
async def submit(
    request: Request,
    owner: WritableOwner,
    messages: Messages,
    file: UploadFile = File(...),
):
    rid = correlation(request)
    settings = messages.auth.settings
    if not settings.enable_video_analysis:
        raise ApiError(
            503,
            "analysis_unavailable",
            "Video analysis is unavailable.",
            correlation=rid,
        )
    await messages.auth.throttle(
        "video_scan", "owner", str(owner.user["_id"]), settings.video_scan_limit, rid
    )
    slots = request.app.state.video_slots
    try:
        slots.acquire_nowait()
    except WouldBlock:
        raise ApiError(
            503,
            "video_busy",
            "Video processing is busy. Try again shortly.",
            correlation=rid,
        ) from None

    settings.video_temp_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(
            prefix="trustgate-video-", dir=settings.video_temp_dir.parent
        ) as directory:
            source = Path(directory) / "upload.video"
            size = 0
            with source.open("xb") as output:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > settings.video_max_upload_bytes:
                        raise ApiError(
                            413,
                            "video_too_large",
                            "The video exceeds the 25 MB upload limit.",
                            correlation=rid,
                        )
                    output.write(chunk)
            validated = await to_thread.run_sync(
                inspect_video_file,
                source,
                settings,
                filename=file.filename,
                content_type=file.content_type,
            )
            result = await to_thread.run_sync(
                run_video_pipeline,
                source,
                validated.probe,
                size,
                settings,
            )
    except VideoRejected as issue:
        raise ApiError(422, issue.code, issue.message, correlation=rid) from None
    except ApiError:
        raise
    except OSError:
        raise ApiError(
            503,
            "video_storage_unavailable",
            "Private video storage is unavailable.",
            correlation=rid,
        ) from None
    finally:
        slots.release()

    preview = f"Video: {result['metadata'].get('durationSeconds', 'unknown')} seconds"
    evidence = IncidentEvidence(
        "video",
        "video",
        result,
        preview,
        0,
        "phase7-video-1",
    )
    pair = await messages.store.persist(owner, evidence, rid)
    if pair is None:
        raise ApiError(
            401,
            "authentication_required",
            "Sign in to continue.",
            correlation=rid,
        )
    return public_incident(*pair)


@router.get("/analysis/video/availability")
async def availability(_owner: Owner, messages: Messages):
    settings = messages.auth.settings
    face_available = settings.video_face_model_path.is_file()
    model_available = settings.video_deepfake_model_path.is_file()
    return {
        "status": "available" if settings.enable_video_analysis else "configured_pipeline_disabled",
        "metadata": "available",
        "frameExtraction": "available",
        "faceDetection": "available" if face_available else "haar_fallback_available",
        "audioExtraction": "available",
        "visualModel": "available" if model_available else "unavailable",
    }
