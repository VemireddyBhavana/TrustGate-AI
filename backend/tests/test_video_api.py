import os
import subprocess
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from mongo_support import assert_mongo_test_target
from test_accounts_mongo import ROOT, setup_account, write

from app.analysis.video.media import ffmpeg_path, ffprobe_path
from app.analysis.video.worker import VideoJobWorker
from app.core.config import Settings
from app.db.auth import VALIDATORS
from app.db.financial import FINANCIAL_VALIDATORS
from app.db.messages import MESSAGE_VALIDATORS, VIDEO_QUEUE_CAPACITY
from app.main import create_app

pytestmark = pytest.mark.mongodb


@pytest.fixture
def video_app(tmp_path):
    if os.environ.get("TRUSTGATE_RUN_MONGODB_INTEGRATION") != "1":
        pytest.skip("Local MongoDB integration requires explicit opt-in.")
    base = Settings(app_env="test")
    ffmpeg, ffprobe = ffmpeg_path(base), ffprobe_path(base)
    if not ffmpeg or not ffprobe:
        pytest.skip("Video integration requires the configured local FFmpeg tools.")
    config = Settings(
        app_env="test",
        enable_live_email=False,
        enable_gemini=False,
        auth_enabled=True,
        auth_jwt_secret=token_urlsafe(48),
        auth_digest_secret=token_urlsafe(48),
        auth_browser_origins=["http://127.0.0.1:5173"],
        cors_allowed_origins=["http://127.0.0.1:5173"],
        enable_video_analysis=True,
        ffmpeg_path=ffmpeg,
        ffprobe_path=ffprobe,
        video_temp_dir=tmp_path / "video-temp",
        video_max_sampled_frames=4,
        video_scan_limit=20,
    )
    config.video_temp_dir.mkdir(parents=True, exist_ok=True)
    (config.video_temp_dir / "worker.heartbeat").write_text("test-worker", encoding="ascii")
    assert_mongo_test_target(config)
    prefix = f"_phase10_video_{uuid4().hex}_"
    app = create_app(config, auth_collection_prefix=prefix)
    with TestClient(app, base_url="https://testserver") as client:
        try:
            yield client, prefix
        finally:

            async def cleanup():
                names = (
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
                )
                for name in names:
                    await app.state.auth_service.store.database.drop_collection(f"{prefix}{name}")

            client.portal.call(cleanup)


def synthetic_mp4(path, ffmpeg):
    subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:r=5:d=1",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-y",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return path.read_bytes()


def test_synthetic_video_is_owned_reportable_and_adapted_without_claiming_deepfake_detection(
    video_app, tmp_path
):
    client, _prefix = video_app
    assert (
        client.post(
            f"{ROOT}/analysis/video",
            headers={"Idempotency-Key": uuid4().hex},
            files={"file": ("upload.mp4", b"no", "video/mp4")},
            data={"consent": "true"},
        ).status_code
        == 401
    )
    setup_account(client)
    base = client.app.state.auth_service.settings
    payload = synthetic_mp4(tmp_path / "synthetic.mp4", ffmpeg_path(base))
    upload_key = uuid4().hex
    declined = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": upload_key},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "false"},
    )
    assert (
        declined.status_code == 422 and declined.json()["error"]["code"] == "video_consent_required"
    )
    response = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": upload_key},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["jobId"]
    assert response.json()["status"] == "queued"
    store = client.app.state.message_service.store
    worker_row = client.portal.call(store.video_worker_jobs.find_one, {"_id": ObjectId(job_id)})
    owner_row = client.portal.call(store.video_jobs.find_one, {"_id": ObjectId(job_id)})
    assert worker_row and "owner_id" not in worker_row and "fingerprint" not in worker_row
    assert owner_row and owner_row["owner_id"]
    assert client.get(f"{ROOT}/analysis/video/jobs/{job_id}").json()["status"] == "queued"
    assert (
        client.portal.call(store.video_queue_state.find_one, {"_id": "global"})["queued_count"] == 1
    )
    worker = VideoJobWorker(
        client.app.state.message_service.store.video_worker_jobs,
        base,
        client.app.state.audio_analyzer,
    )
    assert client.portal.call(worker.process_one)
    assert (
        client.portal.call(store.video_queue_state.find_one, {"_id": "global"})["queued_count"] == 0
    )
    assert client.get(f"{ROOT}/analysis/video/jobs/{job_id}").json()["status"] == "ready"
    response = client.post(f"{ROOT}/analysis/video/jobs/{job_id}/complete", headers=write(client))
    assert response.status_code == 200, response.text
    replay = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": upload_key},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    assert replay.status_code == 200 and replay.json()["id"] == response.json()["id"]
    conflict = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": upload_key},
        files={"file": ("upload.mp4", payload + b"changed", "video/mp4")},
        data={"consent": "true"},
    )
    assert conflict.status_code == 409
    incident = response.json()
    assert incident["kind"] == "video" and incident["source"] == "video"
    result = incident["latestAnalysis"]
    assert result["metadata"]["videoCodec"] == "h264"
    assert result["frameSampling"]["extractedCount"] > 0
    assert result["visualAnalysis"]["finding"] == "not_evaluated"
    assert result["audio"]["extractionStatus"] == "no_audio_track"
    assert "faceBoxes" not in result["faceDetection"]
    assert str(tmp_path) not in response.text and "synthetic.mp4" not in response.text

    listed = client.get(f"{ROOT}/incidents?kind=video")
    assert listed.status_code == 200 and listed.json()["items"][0]["id"] == incident["id"]
    risk = client.post(
        f"{ROOT}/risk/assessments",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        json={"incidentId": incident["id"], "supportingIncidentIds": []},
    )
    assert risk.status_code == 201, risk.text
    assert any(source["kind"] == "video" for source in risk.json()["sources"])
    assert "video_evidence" not in risk.json()["decision"]["missingEvidence"]
    assert any(
        item["code"] == "synthetic_video" and item["status"] == "not_evaluated"
        for item in risk.json()["observations"]
    )
    dashboard = client.get(f"{ROOT}/dashboard").json()
    assert dashboard["summary"]["video"] == 1 and dashboard["summary"]["totalAnalyses"] == 1
    assert dashboard["recentIncidents"][0]["kind"] == "video"

    setup_account(client, "video-other@example.com")
    assert client.get(f"{ROOT}/analysis/video/jobs/{job_id}").status_code == 404
    assert client.get(f"{ROOT}/incidents/{incident['id']}").status_code == 404
    assert client.get(f"{ROOT}/incidents").json()["items"] == []


def test_video_queue_capacity_is_atomic_and_rejects_the_next_upload(video_app, tmp_path):
    client, _prefix = video_app
    setup_account(client)
    settings = client.app.state.auth_service.settings
    payload = synthetic_mp4(tmp_path / "queue-capacity.mp4", ffmpeg_path(settings))
    for _ in range(VIDEO_QUEUE_CAPACITY):
        response = client.post(
            f"{ROOT}/analysis/video",
            headers={**write(client), "Idempotency-Key": uuid4().hex},
            files={"file": ("upload.mp4", payload, "video/mp4")},
            data={"consent": "true"},
        )
        assert response.status_code == 202, response.text

    store = client.app.state.message_service.store
    queue_state = client.portal.call(store.video_queue_state.find_one, {"_id": "global"})
    assert queue_state["queued_count"] == VIDEO_QUEUE_CAPACITY
    assert (
        client.portal.call(store.video_worker_jobs.count_documents, {"status": "queued"})
        == VIDEO_QUEUE_CAPACITY
    )

    full = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    assert full.status_code == 503
    assert full.json()["error"]["code"] == "video_queue_full"
    queue_state = client.portal.call(store.video_queue_state.find_one, {"_id": "global"})
    assert queue_state["queued_count"] == VIDEO_QUEUE_CAPACITY
    assert (
        client.portal.call(store.video_worker_jobs.count_documents, {"status": "queued"})
        == VIDEO_QUEUE_CAPACITY
    )
