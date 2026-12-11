import asyncio
import hashlib
import os
import subprocess
from datetime import timedelta
from secrets import token_urlsafe
from uuid import uuid4

import numpy as np
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from mongo_support import assert_mongo_test_target
from test_accounts_mongo import ROOT, setup_account, write
from test_accounts_mongo import login as login_account
from test_audio_analysis import wav_bytes
from test_financial_mongo import assess as assess_financial

from app.analysis.video.cleanup import cleanup_media_files, expire_stale_jobs
from app.analysis.video.media import ffmpeg_path, ffprobe_path
from app.analysis.video.worker import VideoJobWorker
from app.core.config import Settings
from app.db.auth import VALIDATORS
from app.db.financial import FINANCIAL_VALIDATORS
from app.db.messages import MESSAGE_VALIDATORS, VIDEO_QUEUE_CAPACITY, VideoQueueFull
from app.main import create_app
from app.security.tokens import ACCESS_COOKIE, now_utc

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
        enable_audio_analysis=True,
        audio_ffmpeg_path=ffmpeg,
        audio_ffprobe_path=ffprobe,
        audio_scratch_path=tmp_path / "audio-scratch",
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


def synthetic_mp4_with_audio(path, ffmpeg):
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
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=16000:duration=1",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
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


def test_video_audio_track_is_extracted_and_unavailable_speech_is_not_fabricated(
    video_app, tmp_path
):
    client, _prefix = video_app
    setup_account(client)
    settings = client.app.state.auth_service.settings
    store = client.app.state.message_service.store
    payload = synthetic_mp4_with_audio(tmp_path / "synthetic-tone.mp4", ffmpeg_path(settings))
    admitted = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        files={"file": ("synthetic-tone.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    assert admitted.status_code == 202, admitted.text
    job_id = admitted.json()["jobId"]
    worker = VideoJobWorker(store.video_worker_jobs, settings, queue_state=store.video_queue_state)
    assert client.portal.call(worker.process_one)
    status = client.get(f"{ROOT}/analysis/video/jobs/{job_id}")
    assert status.json()["status"] == "ready"
    incident = client.post(f"{ROOT}/analysis/video/jobs/{job_id}/complete", headers=write(client))
    assert incident.status_code == 200, incident.text
    audio = incident.json()["latestAnalysis"]["audio"]
    assert audio["extractionStatus"] == "extracted"
    assert audio["analysis"]["status"] == "unavailable"
    assert audio["analysis"].get("transcript") is None
    assert list((settings.video_temp_dir / "jobs").glob(".audio-*.wav")) == []


def test_combined_saved_text_audio_video_and_financial_evidence(video_app, tmp_path):
    client, _prefix = video_app
    setup_account(client)
    settings = client.app.state.auth_service.settings
    store = client.app.state.message_service.store

    message = client.post(
        f"{ROOT}/analysis/messages",
        headers=write(client),
        json={"source": "whatsapp", "text": "Send your OTP 123456 now to protect your account."},
    )
    assert message.status_code == 201, message.text
    message_incident = message.json()

    sample_rate = 16000
    samples = (np.sin(2 * np.pi * 440 * np.arange(sample_rate) / sample_rate) * 8000).astype("<i2")
    audio = client.post(
        f"{ROOT}/analysis/audio",
        headers=write(client),
        files={"file": ("synthetic-tone.wav", wav_bytes(samples), "audio/wav")},
        data={"consent": "true", "languageHint": "en"},
    )
    assert audio.status_code == 201, audio.text
    audio_incident = audio.json()
    assert audio_incident["latestAnalysis"]["transcription"]["status"] == "unavailable"
    assert audio_incident["latestAnalysis"]["transcription"]["transcript"] is None

    financial = assess_financial(client)
    assert financial.status_code == 201, financial.text
    financial_incident = financial.json()
    financial_id = financial_incident["latestAnalysis"]["id"]

    payload = synthetic_mp4_with_audio(tmp_path / "combined-tone.mp4", ffmpeg_path(settings))
    admitted = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        files={"file": ("combined-tone.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    assert admitted.status_code == 202, admitted.text
    job_id = admitted.json()["jobId"]
    worker = VideoJobWorker(store.video_worker_jobs, settings, queue_state=store.video_queue_state)
    assert client.portal.call(worker.process_one)
    ready = client.get(f"{ROOT}/analysis/video/jobs/{job_id}")
    assert ready.json()["status"] == "ready"
    video_incident = client.post(
        f"{ROOT}/analysis/video/jobs/{job_id}/complete", headers=write(client)
    )
    assert video_incident.status_code == 200, video_incident.text
    video_record = video_incident.json()
    assert video_record["latestAnalysis"]["audio"]["extractionStatus"] == "extracted"
    assert video_record["latestAnalysis"]["audio"]["analysis"]["status"] == "unavailable"

    assessment = client.post(
        f"{ROOT}/risk/assessments",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        json={
            "financialAssessmentId": financial_id,
            "supportingIncidentIds": [
                message_incident["id"],
                audio_incident["id"],
                video_record["id"],
            ],
        },
    )
    assert assessment.status_code == 201, assessment.text
    result = assessment.json()
    assert result["concern"] == result["disposition"] == "restricted"
    assert result["financialContext"]["amountMinor"] == 50050
    assert result["financialContext"]["beneficiaryId"]
    assert {source["kind"] for source in result["sources"]} >= {"message", "audio", "video"}
    detected_credentials = [
        item
        for item in result["observations"]
        if item["code"] == "credential_disclosure" and item["status"] == "detected"
    ]
    assert len(detected_credentials) == 1
    assert any(
        item["code"] == "synthetic_video" and item["status"] == "not_evaluated"
        for item in result["observations"]
    )
    report = client.get(f"{ROOT}/risk/assessments/{result['id']}/report")
    assert report.status_code == 200
    assert report.json() == {
        "schemaVersion": 1,
        "product": "TrustGate AI",
        "assessment": result,
    }
    assert "synthetic-tone.wav" not in report.text


def test_concurrent_enqueue_transactions_respect_the_database_queue_limit(video_app):
    client, _prefix = video_app
    setup_account(client)
    service = client.app.state.auth_service
    identity = client.portal.call(
        service.require_owner,
        client.cookies.get(ACCESS_COOKIE),
        "127.0.0.1",
        "concurrent-video-test",
    )
    store = client.app.state.message_service.store
    reservations = []
    for _ in range(VIDEO_QUEUE_CAPACITY + 3):
        key = uuid4().hex
        digest = service.tokens.digest("video_idempotency", f"{identity.user['_id']}:{key}")
        fingerprint = hashlib.sha256(key.encode("ascii")).hexdigest()
        reservation, created = client.portal.call(
            store.reserve_video, identity, digest, fingerprint, now_utc()
        )
        assert created
        reservations.append((reservation["_id"], fingerprint))
    settings = client.app.state.auth_service.settings

    async def enqueue_all():
        async def enqueue(reservation_id, fingerprint):
            try:
                return await store.enqueue_video(
                    identity,
                    reservation_id,
                    fingerprint,
                    ".mp4",
                    "video/mp4",
                    1024,
                    settings.video_job_timeout_seconds,
                    now_utc(),
                    settings.video_queue_seconds,
                )
            except VideoQueueFull as error:
                return error

        return await asyncio.gather(*(enqueue(*row) for row in reservations))

    results = client.portal.call(enqueue_all)
    accepted = [result for result in results if not isinstance(result, VideoQueueFull)]
    rejected = [result for result in results if isinstance(result, VideoQueueFull)]
    assert len(accepted) == VIDEO_QUEUE_CAPACITY
    assert len(rejected) == 3
    queue_state = client.portal.call(store.video_queue_state.find_one, {"_id": "global"})
    assert queue_state["queued_count"] == VIDEO_QUEUE_CAPACITY
    assert (
        client.portal.call(store.video_worker_jobs.count_documents, {"status": "queued"})
        == VIDEO_QUEUE_CAPACITY
    )


def test_queued_video_cancellation_is_owner_scoped_and_cleanup_removes_its_file(
    video_app, tmp_path
):
    client, _prefix = video_app
    setup_account(client)
    settings = client.app.state.auth_service.settings
    store = client.app.state.message_service.store
    payload = synthetic_mp4(tmp_path / "cancel.mp4", ffmpeg_path(settings))
    admitted = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    assert admitted.status_code == 202, admitted.text
    job_id = admitted.json()["jobId"]
    job_file = settings.video_temp_dir / "jobs" / f"{job_id}.mp4"
    assert job_file.is_file()

    setup_account(client, "video-other@example.com")
    foreign_cancel = client.post(
        f"{ROOT}/analysis/video/jobs/{job_id}/cancel", headers=write(client)
    )
    assert foreign_cancel.status_code == 404
    login_account(client)
    cancelled = client.post(f"{ROOT}/analysis/video/jobs/{job_id}/cancel", headers=write(client))
    assert cancelled.status_code == 200
    assert cancelled.json() == {"jobId": job_id, "status": "cancelled"}
    assert client.get(f"{ROOT}/analysis/video/jobs/{job_id}").json()["status"] == "cancelled"
    queue_state = client.portal.call(store.video_queue_state.find_one, {"_id": "global"})
    assert queue_state["queued_count"] == 0

    removed = client.portal.call(
        cleanup_media_files,
        store.video_worker_jobs,
        settings.video_temp_dir,
        settings.video_temp_dir / "audio-work",
    )
    assert removed["job_inputs"] == 1
    assert not job_file.exists()


def test_independent_cleanup_expires_abandoned_queue_and_worker_leases(video_app, tmp_path):
    client, _prefix = video_app
    setup_account(client)
    settings = client.app.state.auth_service.settings
    store = client.app.state.message_service.store
    payload = synthetic_mp4(tmp_path / "expired.mp4", ffmpeg_path(settings))
    admitted = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    job_id = admitted.json()["jobId"]
    job_oid = ObjectId(job_id)
    job_file = settings.video_temp_dir / "jobs" / f"{job_id}.mp4"
    client.portal.call(
        store.video_worker_jobs.update_one,
        {"_id": job_oid},
        {"$set": {"queue_expires_at": now_utc() - timedelta(seconds=1)}},
    )
    expired = client.portal.call(
        expire_stale_jobs,
        store.video_worker_jobs,
        store.video_queue_state,
        settings.video_temp_dir,
    )
    assert expired == 1
    row = client.portal.call(store.video_worker_jobs.find_one, {"_id": job_oid})
    assert row["status"] == "failed" and row["error_code"] == "job_expired"
    assert not job_file.exists()
    assert (
        client.portal.call(store.video_queue_state.find_one, {"_id": "global"})["queued_count"] == 0
    )

    second = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    second_id = second.json()["jobId"]
    second_oid = ObjectId(second_id)
    second_file = settings.video_temp_dir / "jobs" / f"{second_id}.mp4"
    worker = VideoJobWorker(
        store.video_worker_jobs,
        settings,
        queue_state=store.video_queue_state,
    )
    claimed = client.portal.call(worker.claim)
    assert claimed and claimed["_id"] == second_oid and claimed["attempts"] == 1
    client.portal.call(
        store.video_worker_jobs.update_one,
        {"_id": second_oid, "status": "running"},
        {"$set": {"lease_until": now_utc() - timedelta(seconds=1)}},
    )
    expired_running = client.portal.call(
        expire_stale_jobs,
        store.video_worker_jobs,
        store.video_queue_state,
        settings.video_temp_dir,
    )
    assert expired_running == 1
    row = client.portal.call(store.video_worker_jobs.find_one, {"_id": second_oid})
    assert row["status"] == "failed" and row["attempts"] == 1
    assert not second_file.exists()


def test_cleanup_preserves_live_job_and_unrelated_or_recent_paths(video_app, tmp_path):
    client, _prefix = video_app
    setup_account(client)
    settings = client.app.state.auth_service.settings
    store = client.app.state.message_service.store
    payload = synthetic_mp4(tmp_path / "active.mp4", ffmpeg_path(settings))
    admitted = client.post(
        f"{ROOT}/analysis/video",
        headers={**write(client), "Idempotency-Key": uuid4().hex},
        files={"file": ("upload.mp4", payload, "video/mp4")},
        data={"consent": "true"},
    )
    job_id = admitted.json()["jobId"]
    job_file = settings.video_temp_dir / "jobs" / f"{job_id}.mp4"
    old_upload = settings.video_temp_dir / "trustgate-video-abandoned01"
    old_upload.mkdir()
    (old_upload / "partial").write_bytes(b"synthetic")
    old_time = now_utc().timestamp() - 7200
    os.utime(old_upload, (old_time, old_time))
    unrelated = settings.video_temp_dir / "keep-this-directory"
    unrelated.mkdir()
    (unrelated / "marker.txt").write_text("keep", encoding="ascii")
    os.utime(unrelated, (old_time, old_time))
    scratch = settings.video_temp_dir / "audio-work"
    scratch.mkdir()
    active_scratch = scratch / "decode-recentfixture"
    active_scratch.mkdir()
    (active_scratch / "pcm").write_bytes(b"active")
    result = client.portal.call(
        cleanup_media_files, store.video_worker_jobs, settings.video_temp_dir, scratch
    )
    assert result["job_inputs"] == 0 and job_file.is_file()
    assert not old_upload.exists()
    assert unrelated.joinpath("marker.txt").is_file()
    assert active_scratch.is_dir()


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
