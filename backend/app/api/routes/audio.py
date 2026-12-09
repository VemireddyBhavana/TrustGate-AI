from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from anyio import WouldBlock, to_thread
from fastapi import APIRouter, Depends, Request

from app.analysis.audio.media import AudioFailure
from app.api.dependencies import Owner, WritableOwner, correlation
from app.api.routes.messages import Messages
from app.core.errors import ApiError
from app.db.messages import IncidentEvidence
from app.schemas.audio import AudioIncident
from app.security.audio_upload import receive_audio
from app.services.audio_analysis import AudioAnalyzer
from app.services.messages import public_incident

router = APIRouter(tags=["audio analysis"])


def analyzer(request: Request) -> AudioAnalyzer:
    configured = request.app.state.audio_analyzer
    if configured is None:
        raise ApiError(
            503,
            "audio_unavailable",
            "Local audio analysis is unavailable.",
            correlation=correlation(request),
        )
    return configured


Audio = Annotated[AudioAnalyzer, Depends(analyzer)]


@router.get("/analysis/audio/availability")
async def availability(_owner: Owner, audio: Audio):
    return audio.availability()


@router.post(
    "/analysis/audio",
    status_code=201,
    response_model=AudioIncident,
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
                            "languageHint": {"type": "string", "enum": ["auto", "en", "hi", "te"]},
                        },
                    }
                }
            },
        },
    },
)
async def analyze(request: Request, owner: WritableOwner, audio: Audio, messages: Messages):
    rid = correlation(request)
    status = audio.availability()
    if status["status"] != "available":
        raise ApiError(503, "audio_unavailable", status["reason"], correlation=rid)
    await messages.auth.throttle(
        "audio_scan", "owner", str(owner.user["_id"]), audio.settings.audio_scan_limit, rid
    )
    slots = request.app.state.audio_slots
    try:
        slots.acquire_nowait()
    except WouldBlock:
        raise ApiError(
            503,
            "audio_busy",
            "Audio processing is busy. Try again shortly.",
            correlation=rid,
        ) from None
    try:
        with TemporaryDirectory(prefix="upload-", dir=audio.workspace) as directory:
            path = Path(directory) / "upload.wav"
            options = await receive_audio(request, path, audio.settings.audio_max_bytes)
            result = await to_thread.run_sync(audio.analyze_audio_file, path, options)
        text = result.textAnalysis
        preview = (result.transcription.transcript or "No transcript available")[:160]
        event = IncidentEvidence(
            "audio",
            "audio",
            result.model_dump(),
            preview,
            len(text.signals) if text else 0,
            text.rulesetVersion if text else "phase6-audio-1",
        )
        pair = await messages.store.persist(owner, event, rid)
    except AudioFailure as issue:
        raise ApiError(issue.status, issue.code, str(issue), correlation=rid) from None
    except OSError:
        raise ApiError(
            503,
            "audio_storage_unavailable",
            "Private audio storage is unavailable.",
            correlation=rid,
        ) from None
    finally:
        slots.release()
    if pair is None:
        raise ApiError(401, "authentication_required", "Sign in to continue.", correlation=rid)
    return public_incident(*pair)
