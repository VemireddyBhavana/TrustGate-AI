from __future__ import annotations

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from bson import ObjectId
from fastapi import APIRouter, Header, Request, Response

from app.analysis.video.media import ffmpeg_path, ffprobe_path
from app.analysis.video.storage import ensure_video_directory
from app.analysis.video.validation import ALLOWED_EXTENSIONS, VideoRejected, validate_upload_headers
from app.analysis.video.worker import worker_is_available
from app.api.dependencies import Owner, WritableOwner, correlation
from app.api.routes.messages import Messages
from app.core.errors import ApiError
from app.db.messages import IncidentEvidence, VideoQueueFull
from app.schemas.financial import IDD_KEY
from app.security.tokens import now_utc
from app.security.video_upload import VideoUploadFailure, receive_video
from app.services.messages import public_incident

router = APIRouter(tags=["video analysis"])


def job_summary(job: dict) -> dict:
    result = {"jobId": str(job["_id"]), "status": job["status"]}
    if job.get("error_code"):
        result["errorCode"] = job["error_code"]
    return result


def parse_job_id(value: str, rid: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise ApiError(404, "video_job_not_found", "Video job was not found.", correlation=rid)
    return ObjectId(value)


def current_worker(settings) -> bool:
    return worker_is_available(settings.video_temp_dir)


@router.post(
    "/analysis/video",
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file", "consent"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "consent": {"type": "boolean"},
                        },
                    }
                }
            },
        },
    },
)
async def submit(
    request: Request,
    response: Response,
    owner: WritableOwner,
    messages: Messages,
    key: str = Header(alias="Idempotency-Key", pattern=IDD_KEY),
):
    rid = correlation(request)
    settings = messages.auth.settings
    if not settings.enable_video_analysis:
        raise ApiError(
            503, "analysis_unavailable", "Video analysis is unavailable.", correlation=rid
        )
    await messages.auth.throttle(
        "video_scan", "owner", str(owner.user["_id"]), settings.video_scan_limit, rid
    )

    reservation = None
    reservation_created = False
    fingerprint = None
    target = None
    enqueued = False
    enqueue_started = False
    try:
        ensure_video_directory(settings.video_temp_dir, shared_group=settings.video_shared_storage)
        jobs_dir = settings.video_temp_dir / "jobs"
        ensure_video_directory(jobs_dir, shared_group=settings.video_shared_storage)
        with TemporaryDirectory(
            prefix="trustgate-video-", dir=settings.video_temp_dir
        ) as directory:
            ensure_video_directory(Path(directory), shared_group=settings.video_shared_storage)
            source = Path(directory) / "upload.video"
            filename, content_type, size, content_digest = await receive_video(
                request, source, settings.video_max_upload_bytes
            )
            source.chmod(0o660 if settings.video_shared_storage else 0o600)
            try:
                safe_filename = validate_upload_headers(filename, content_type, size, settings)
            except VideoRejected as issue:
                status = 503 if issue.code == "media_tools_unavailable" else 422
                raise ApiError(status, issue.code, issue.message, correlation=rid) from None
            extension = Path(safe_filename).suffix.lower()
            if extension not in ALLOWED_EXTENSIONS:
                raise ApiError(
                    422, "unsupported_video", "Use MP4, MOV, WebM, AVI, or MKV.", correlation=rid
                )
            normalized_type = (content_type or "").partition(";")[0].strip().lower()
            key_digest = messages.auth.tokens.digest(
                "video_idempotency", f"{owner.user['_id']}:{key}"
            )
            fingerprint = hashlib.sha256(
                f"{content_digest}:{size}:{extension}:{normalized_type}".encode("ascii")
            ).hexdigest()
            reservation, reservation_created = await messages.store.reserve_video(
                owner, key_digest, fingerprint, now_utc()
            )
            if reservation is None:
                raise ApiError(
                    401, "authentication_required", "Sign in to continue.", correlation=rid
                )
            if not reservation_created:
                if reservation["request_fingerprint"] != fingerprint:
                    raise ApiError(
                        409,
                        "idempotency_conflict",
                        "This key belongs to another upload.",
                        correlation=rid,
                    )
                if reservation["status"] == "completed":
                    existing = await messages.store.get_owned(owner, reservation.get("incident_id"))
                    if existing is None:
                        raise ApiError(
                            409,
                            "video_replay_unavailable",
                            "The saved upload result is unavailable.",
                            correlation=rid,
                        )
                    response.status_code = 200
                    return public_incident(*existing)
                job = await messages.store.get_video_job(owner, reservation["_id"])
                if job is None:
                    raise ApiError(
                        409,
                        "video_in_progress",
                        "This upload is already being received.",
                        correlation=rid,
                    )
                response.status_code = 202
                response.headers["Location"] = f"/api/v1/analysis/video/jobs/{job['_id']}"
                return job_summary(job)

            if not current_worker(settings):
                raise ApiError(
                    503,
                    "video_worker_unavailable",
                    "The isolated video worker is unavailable.",
                    correlation=rid,
                )

            target = jobs_dir / f"{reservation['_id']}{extension}"
            target.unlink(missing_ok=True)
            source.rename(target)
            target.chmod(0o660 if settings.video_shared_storage else 0o600)
            enqueue_started = True
            try:
                job = await messages.store.enqueue_video(
                    owner,
                    reservation["_id"],
                    fingerprint,
                    extension,
                    normalized_type or "application/octet-stream",
                    size,
                    settings.video_job_timeout_seconds,
                    now_utc(),
                    settings.video_queue_seconds,
                )
            except VideoQueueFull:
                target.unlink(missing_ok=True)
                await messages.store.release_video(owner, reservation["_id"], fingerprint)
                raise ApiError(
                    503,
                    "video_queue_full",
                    "Video analysis is busy. Try again shortly.",
                    correlation=rid,
                ) from None
            if job is None:
                target.unlink(missing_ok=True)
                await messages.store.release_video(owner, reservation["_id"], fingerprint)
                raise ApiError(
                    401, "authentication_required", "Sign in to continue.", correlation=rid
                )
            enqueued = True
            response.status_code = 202
            response.headers["Location"] = f"/api/v1/analysis/video/jobs/{job['_id']}"
            return job_summary(job)
    except VideoUploadFailure as issue:
        raise ApiError(issue.status, issue.code, str(issue), correlation=rid) from None
    except OSError:
        raise ApiError(
            503,
            "video_storage_unavailable",
            "Private video storage is unavailable.",
            correlation=rid,
        ) from None
    finally:
        if reservation_created and reservation is not None and not enqueued and not enqueue_started:
            if target is not None:
                target.unlink(missing_ok=True)
            await messages.store.release_video(owner, reservation["_id"], fingerprint)


@router.get("/analysis/video/jobs/{job_id}")
async def job_status(job_id: str, request: Request, owner: Owner, messages: Messages):
    rid = correlation(request)
    await messages.auth.throttle(
        "video_job_read",
        "owner",
        str(owner.user["_id"]),
        messages.auth.settings.scam_read_limit,
        rid,
    )
    identifier = parse_job_id(job_id, rid)
    job = await messages.store.get_video_job(owner, identifier)
    if job is None:
        raise ApiError(404, "video_job_not_found", "Video job was not found.", correlation=rid)
    if job["status"] == "completed":
        incident = await messages.store.get_owned(owner, job.get("incident_id"))
        if incident is None:
            raise ApiError(404, "video_job_not_found", "Video job was not found.", correlation=rid)
        return {**job_summary(job), "incident": public_incident(*incident)}
    return job_summary(job)


@router.post("/analysis/video/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, request: Request, owner: WritableOwner, messages: Messages):
    rid = correlation(request)
    await messages.auth.throttle(
        "video_job_cancel",
        "owner",
        str(owner.user["_id"]),
        messages.auth.settings.video_scan_limit,
        rid,
    )
    identifier = parse_job_id(job_id, rid)
    job = await messages.store.cancel_video(owner, identifier)
    if job is None:
        raise ApiError(404, "video_job_not_found", "Video job was not found.", correlation=rid)
    if job.get("status") != "cancelled":
        raise ApiError(
            409,
            "video_job_not_cancellable",
            "Only a queued video job can be cancelled.",
            correlation=rid,
        )
    return {"jobId": str(identifier), "status": "cancelled"}


@router.post("/analysis/video/jobs/{job_id}/complete")
async def complete_job(job_id: str, request: Request, owner: WritableOwner, messages: Messages):
    rid = correlation(request)
    await messages.auth.throttle(
        "video_job_complete",
        "owner",
        str(owner.user["_id"]),
        messages.auth.settings.video_scan_limit,
        rid,
    )
    identifier = parse_job_id(job_id, rid)
    job = await messages.store.get_video_job(owner, identifier)
    if job is None:
        raise ApiError(404, "video_job_not_found", "Video job was not found.", correlation=rid)
    if job["status"] == "completed":
        incident = await messages.store.get_owned(owner, job.get("incident_id"))
        if incident is None:
            raise ApiError(404, "video_job_not_found", "Video job was not found.", correlation=rid)
        return public_incident(*incident)
    if job["status"] == "failed":
        raise ApiError(
            422,
            job.get("error_code", "processing_failed"),
            "The video could not be analyzed.",
            correlation=rid,
        )
    if job["status"] != "ready" or not isinstance(job.get("result"), dict):
        raise ApiError(
            409, "video_job_not_ready", "Video analysis is not ready for review.", correlation=rid
        )

    result = job["result"]
    audio_text = (result.get("audio") or {}).get("analysis", {}).get("textAnalysis") or {}
    evidence = IncidentEvidence(
        "video",
        "video",
        result,
        f"Video: {result['metadata'].get('durationSeconds', 'unknown')} seconds",
        len(audio_text.get("signals") or []),
        audio_text.get("rulesetVersion") or "phase7-video-1",
    )
    pair = await messages.store.persist(
        owner,
        evidence,
        rid,
        video_reservation=identifier,
        video_fingerprint=job["fingerprint"],
        video_job_id=identifier,
    )
    if pair is None:
        raise ApiError(401, "authentication_required", "Sign in to continue.", correlation=rid)
    return public_incident(*pair)


@router.get("/analysis/video/availability")
async def availability(_owner: Owner, messages: Messages, request: Request):
    settings = messages.auth.settings
    face_available = settings.video_face_model_path.is_file()
    model_available = settings.video_deepfake_model_path.is_file()
    analyzer = request.app.state.audio_analyzer
    audio_status = (
        analyzer.availability()
        if analyzer
        else {"status": "unavailable", "reason": "Audio analyzer is unavailable."}
    )
    worker_available = current_worker(settings)
    enabled = settings.enable_video_analysis and worker_available
    return {
        "status": "available"
        if enabled
        else "worker_unavailable"
        if settings.enable_video_analysis
        else "configured_pipeline_disabled",
        "worker": "available" if worker_available else "unavailable",
        "metadata": "available",
        "frameExtraction": "available"
        if ffmpeg_path(settings) and ffprobe_path(settings)
        else "requires_ffmpeg",
        "faceDetection": "available" if face_available else "haar_fallback_available",
        "audioExtraction": "available" if ffmpeg_path(settings) else "requires_ffmpeg",
        "speechAnalysis": audio_status.get("status", "unavailable"),
        "visualModel": "unavailable" if not model_available else "not_evaluated_unvalidated",
    }
