import os
import shutil
from secrets import token_urlsafe
from uuid import uuid4

import numpy as np
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from mongo_support import assert_mongo_test_target
from pymongo.errors import OperationFailure
from test_accounts_mongo import ROOT, setup_account, write
from test_audio_analysis import wav_bytes
from test_financial_mongo import assess, record

from app.core.config import BACKEND_DIR, Settings
from app.db.auth import VALIDATORS
from app.db.financial import FINANCIAL_VALIDATORS
from app.db.messages import MESSAGE_VALIDATORS
from app.main import create_app

pytestmark = pytest.mark.mongodb
SCAN = f"{ROOT}/analysis/audio"


@pytest.fixture
def audio_app(tmp_path):
    if os.environ.get("TRUSTGATE_RUN_MONGODB_INTEGRATION") != "1":
        pytest.skip("Local MongoDB integration requires explicit opt-in.")
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("Audio integration needs the configured FFmpeg tools.")
    pytest.importorskip("python_multipart")
    config = Settings(
        app_env="test",
        enable_live_email=False,
        enable_gemini=False,
        auth_enabled=True,
        auth_jwt_secret=token_urlsafe(48),
        auth_digest_secret=token_urlsafe(48),
        enable_audio_analysis=True,
        audio_scratch_path=tmp_path / "media",
        audio_scan_limit=20,
    )
    assert_mongo_test_target(config)
    prefix = f"_phase6_{uuid4().hex}_"
    with TestClient(
        create_app(config, auth_collection_prefix=prefix), base_url="https://testserver"
    ) as client:
        store = client.app.state.message_service.store
        try:
            yield client, store
        finally:

            async def cleanup():
                for name in (
                    *FINANCIAL_VALIDATORS,
                    *MESSAGE_VALIDATORS,
                    "video_uploads",
                    "video_jobs",
                    "video_worker_jobs",
                    "video_queue_state",
                    *VALIDATORS,
                    "contacts",
                    "verification_requests",
                    "resend_webhook_events",
                ):
                    await store.auth.database.drop_collection(f"{prefix}{name}")

            client.portal.call(cleanup)


def upload(client, data, *, name="test.wav", media="audio/wav", consent="true", headers=None):
    return client.post(
        SCAN,
        headers=write(client) if headers is None else headers,
        files={"file": (name, data, media)},
        data={
            "consent": consent,
            "languageHint": "en",
        },
    )


def test_upload_rejects_invalid_requests_and_cleans_files(audio_app):
    client, store = audio_app
    waveform = wav_bytes(np.zeros(16000))
    assert upload(client, waveform, headers={}).status_code == 401
    setup_account(client)
    assert upload(client, waveform, headers={}).status_code == 403
    assert (
        upload(client, waveform, consent="false").json()["error"]["code"]
        == "audio_consent_required"
    )
    assert upload(client, waveform, name="../secret.wav").status_code == 422
    assert upload(client, waveform, name="recording.mp3").status_code == 415
    assert upload(client, waveform, media="text/html").status_code == 415
    assert upload(client, b"fictional upload").status_code == 422
    assert upload(client, b"").status_code == 422
    analyzer = client.app.state.audio_analyzer
    analyzer.settings.audio_max_bytes = 1024
    assert upload(client, waveform).status_code == 413
    assert list(analyzer.workspace.iterdir()) == []
    assert client.portal.call(store.incidents.count_documents, {}) == 0


def test_owned_silent_audio_persists_with_evidence_and_atomic_audit(audio_app, monkeypatch):
    client, store = audio_app
    setup_account(client)
    waveform = wav_bytes(np.zeros(16000))
    assert client.get(f"{ROOT}/incidents").json() == {"items": [], "nextCursor": None}
    slots = client.app.state.audio_slots
    client.portal.call(slots.acquire)
    try:
        assert upload(client, waveform).json()["error"]["code"] == "audio_busy"
    finally:
        client.portal.call(slots.release)

    async def failed(*_args, **_kwargs):
        raise OperationFailure("Synthetic audit error")

    with monkeypatch.context() as patch:
        patch.setattr(store.auth, "audit", failed)
        assert upload(client, waveform).status_code == 503
        assert client.portal.call(store.incidents.count_documents, {}) == 0
        assert client.portal.call(store.results.count_documents, {}) == 0
    response = upload(client, waveform)
    assert response.status_code == 201, response.text
    assert response.headers["Cache-Control"] == "no-store"
    incident = response.json()
    assert incident["kind"] == "audio"
    result = incident["latestAnalysis"]
    assert result["transcription"]["status"] == "not_evaluated"
    assert result["acoustic"]["silenceRatio"] == 1
    assert result["syntheticVoice"]["status"] == "unavailable"
    iid = ObjectId(incident["id"])
    assert (
        client.portal.call(
            store.auth.audits.count_documents,
            {
                "event_type": "audio_analyzed",
                "target_id": iid,
            },
        )
        == 1
    )
    assert client.get(f"{ROOT}/incidents?kind=audio").json()["items"][0]["id"] == str(iid)
    assert client.get(f"{ROOT}/incidents?kind=message").json()["items"] == []
    assert client.get(f"{ROOT}/incidents/{iid}").status_code == 200
    analyzer = client.app.state.audio_analyzer
    assert list(analyzer.workspace.iterdir()) == []
    analyzer.settings.audio_scan_limit = 1
    assert upload(client, waveform).status_code == 429
    setup_account(client, "audio-other@example.com")
    assert client.get(f"{ROOT}/incidents").json()["items"] == []
    assert client.get(f"{ROOT}/incidents/{iid}").status_code == 404
    assert assess(client, message=str(iid)).status_code == 404


def test_actual_spoken_credential_is_redacted_and_restricts_simulator(audio_app):
    client, store = audio_app
    fixture = BACKEND_DIR.parent / ".local" / "audio-fixtures" / "credential-tts.wav"
    analyzer = client.app.state.audio_analyzer
    if not fixture.is_file() or analyzer.speech.reason:
        pytest.skip("This integration case requires the verified local model and TTS fixture.")
    setup_account(client)
    response = upload(client, fixture.read_bytes())
    assert response.status_code == 201, response.text
    incident = response.json()
    result = incident["latestAnalysis"]
    assert result["transcription"]["status"] == "available"
    assert result["transcription"]["segments"] == []
    assert "withheld" in result["transcription"]["transcript"]
    assert result["textAnalysis"]["credentialDisclosure"]
    stored = client.portal.call(store.results.find_one, {"_id": ObjectId(result["id"])})
    assert stored["result"] == {
        key: value for key, value in result.items() if key not in {"id", "resultVersion"}
    }
    assessed = assess(client, message=incident["id"])
    assert assessed.status_code == 201, assessed.text
    assert assessed.json()["latestAnalysis"]["credentialRestricted"]
    assert record(client, assessed.json()).json()["error"]["code"] == "credential_disclosure"
    assert list(analyzer.workspace.iterdir()) == []
