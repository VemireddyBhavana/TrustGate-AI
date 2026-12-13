import asyncio
import csv
import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from starlette.requests import Request

from app.analysis.video.deepfake_detection import evaluate_visual_model
from app.analysis.video.frame_extraction import sample_timestamps
from app.analysis.video.media import SAFE_PROTOCOLS, MediaToolError, ffprobe_path, run_media_command
from app.analysis.video.metadata import extract_metadata
from app.analysis.video.pipeline import run_video_pipeline
from app.analysis.video.validation import VideoRejected, validate_probed_video
from app.analysis.video.worker import exclusive_worker_lock, worker_is_available
from app.core.config import Settings
from app.security.body_limit import AuthRequestLimits
from app.security.video_upload import VideoUploadFailure, receive_video


def probe_fixture():
    return {
        "format": {"format_name": "mov,mp4,m4a,3gp", "duration": "2.000", "size": "21790"},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 320,
                "height": 240,
                "avg_frame_rate": "25/1",
                "r_frame_rate": "25/1",
                "duration": "2.000",
                "nb_frames": "50",
            },
            {"codec_type": "audio", "codec_name": "aac"},
        ],
    }


def test_sample_timestamps_are_bounded_and_uniform():
    stamps = sample_timestamps(2.0, 32)
    assert len(stamps) == 32
    assert stamps[0] == 0.0
    assert stamps[-1] == 1.96


def test_metadata_uses_actual_probe_values():
    metadata = extract_metadata(probe_fixture(), 21790)
    assert metadata["durationSeconds"] == 2.0
    assert metadata["resolution"] == "320x240"
    assert metadata["frameRate"] == 25.0
    assert metadata["reportedFrameCount"] == 50
    assert metadata["audioTrackAvailable"] is True
    assert metadata["variableFrameRate"] is False


def test_validation_rejects_long_and_oversized_video():
    settings = Settings(app_env="test", auth_enabled=False)
    long_probe = probe_fixture()
    long_probe["format"]["duration"] = "61.0"
    long_probe["streams"][0]["duration"] = "61.0"
    try:
        validate_probed_video(long_probe, 1000, settings)
    except VideoRejected as error:
        assert error.code == "video_too_long"
    else:
        raise AssertionError("A 61-second video must be rejected")

    too_large = probe_fixture()
    too_large["format"]["size"] = str(settings.video_max_upload_bytes + 1)
    try:
        validate_probed_video(too_large, settings.video_max_upload_bytes + 1, settings)
    except VideoRejected as error:
        assert error.code == "video_too_large"
    else:
        raise AssertionError("An oversized video must be rejected")


def test_missing_deepfake_model_is_explicit(tmp_path: Path):
    result = evaluate_visual_model(tmp_path / "missing.onnx")
    assert result["status"] == "unavailable"
    assert result["finding"] == "not_evaluated"
    assert result["framePredictions"] == []


def multipart(file_bytes=b"synthetic-video", *, consent=b"true", filename=b"clip.mp4"):
    boundary = b"phase10-boundary"
    body = (
        b"--"
        + boundary
        + b'\r\nContent-Disposition: form-data; name="file"; filename="'
        + filename
        + b'"\r\n'
        b"Content-Type: video/mp4\r\n\r\n" + file_bytes + b"\r\n"
        b"--"
        + boundary
        + b'\r\nContent-Disposition: form-data; name="consent"\r\n\r\n'
        + consent
        + b"\r\n"
        b"--" + boundary + b"--\r\n"
    )
    return boundary, body


def request_for(body, boundary, *, content_length=True):
    headers = [(b"content-type", b"multipart/form-data; boundary=" + boundary)]
    if content_length:
        headers.append((b"content-length", str(len(body)).encode("ascii")))
    delivered = False

    async def receive():
        nonlocal delivered
        if delivered:
            return {"type": "http.request", "body": b"", "more_body": False}
        delivered = True
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/analysis/video",
        "raw_path": b"/api/v1/analysis/video",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 5174),
        "state": {},
        "extensions": {},
    }
    return Request(scope, receive)


def test_video_upload_streams_one_bounded_file_and_requires_explicit_consent(tmp_path):
    boundary, body = multipart()
    target = tmp_path / "upload.video"
    filename, content_type, size, digest = asyncio.run(
        receive_video(request_for(body, boundary), target, 64)
    )
    assert (filename, content_type, size, digest) == (
        "clip.mp4",
        "video/mp4",
        len(b"synthetic-video"),
        hashlib.sha256(b"synthetic-video").hexdigest(),
    )
    assert target.read_bytes() == b"synthetic-video"

    boundary, body = multipart(consent=b"false")
    with pytest.raises(VideoUploadFailure, match="Confirm permission") as error:
        asyncio.run(receive_video(request_for(body, boundary), tmp_path / "declined.video", 64))
    assert error.value.code == "video_consent_required"

    boundary, body = multipart(file_bytes=b"x" * 65)
    with pytest.raises(VideoUploadFailure) as error:
        asyncio.run(receive_video(request_for(body, boundary), tmp_path / "oversized.video", 64))
    assert error.value.status == 413


def test_video_worker_lock_rejects_a_second_local_process(tmp_path):
    with exclusive_worker_lock(tmp_path):
        with pytest.raises(RuntimeError, match="already active"):
            with exclusive_worker_lock(tmp_path):
                pass


def test_video_worker_availability_requires_a_fresh_non_symlink_heartbeat(tmp_path):
    directory = tmp_path / "private-video"
    directory.mkdir()
    assert not worker_is_available(directory)
    heartbeat = directory / "worker.heartbeat"
    heartbeat.write_text("local-worker", encoding="ascii")
    heartbeat_time = heartbeat.stat().st_mtime
    assert worker_is_available(directory, now=heartbeat_time)
    assert not worker_is_available(directory, now=heartbeat_time + 16)


def test_video_middleware_does_not_buffer_multipart_before_the_streaming_cap():
    boundary, body = multipart(file_bytes=b"x" * 9000)
    seen = []

    async def app(scope, receive, send):
        message = await receive()
        seen.append(message["body"])
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    delivered = False

    async def receive():
        nonlocal delivered
        if delivered:
            return {"type": "http.request", "body": b"", "more_body": False}
        delivered = True
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/analysis/video",
        "headers": [(b"content-type", b"multipart/form-data; boundary=" + boundary)],
    }
    messages = []

    async def send(message):
        messages.append(message)

    asyncio.run(AuthRequestLimits(app, "/api/v1")(scope, receive, send))
    assert messages[0]["status"] == 204
    assert len(seen[0]) == len(body)


def test_video_pipeline_removes_extracted_audio_if_a_later_step_fails(tmp_path, monkeypatch):
    from app.analysis.video import pipeline

    audio_file = tmp_path / "extracted.wav"
    audio_file.write_bytes(b"synthetic audio")
    monkeypatch.setattr(pipeline, "extract_metadata", lambda *_: {"durationSeconds": 1.0})
    monkeypatch.setattr(
        pipeline,
        "extract_frames",
        lambda *_, **__: {
            "frames": [],
            "strategy": "test",
            "requestedCount": 1,
            "timestamps": [],
            "extractedCount": 0,
            "decodeFailures": 0,
            "coverage": "unavailable",
        },
    )
    monkeypatch.setattr(
        pipeline,
        "detect_faces",
        lambda *_: {
            "status": "unavailable",
            "detector": {},
            "detectedFaceCount": 0,
            "faceBoxes": [],
            "framesContainingFaces": 0,
            "faceCoverageRatio": 0.0,
            "minimumFaceSize": 40,
            "limitations": [],
        },
    )
    monkeypatch.setattr(
        pipeline, "analyze_quality", lambda *_: {"findings": [], "coverage": "unavailable"}
    )
    monkeypatch.setattr(
        pipeline,
        "evaluate_visual_model",
        lambda *_: {"status": "unavailable", "finding": "not_evaluated"},
    )
    monkeypatch.setattr(
        pipeline,
        "extract_audio",
        lambda *_, **__: {
            "status": "extracted",
            "available": True,
            "path": audio_file,
            "details": {},
        },
    )
    monkeypatch.setattr(
        pipeline,
        "analyze_extracted_audio",
        lambda *_: (_ for _ in ()).throw(RuntimeError("synthetic failure")),
    )
    with pytest.raises(RuntimeError, match="synthetic failure"):
        run_video_pipeline(tmp_path / "upload.mp4", {}, 1, Settings(app_env="test"))
    assert not audio_file.exists()


def _pid_is_running(pid: int) -> bool:
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        tasklist = Path(system_root) / "System32" / "tasklist.exe" if system_root else None
        if tasklist is not None and tasklist.is_file():
            result = subprocess.run(
                [str(tasklist), "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            return any(
                len(row) > 1 and row[1] == str(pid)
                for row in csv.reader(result.stdout.splitlines())
            )
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    proc_stat = Path(f"/proc/{pid}/stat")
    if proc_stat.is_file():
        try:
            if proc_stat.read_text(encoding="ascii").split(") ", 1)[1].startswith("Z "):
                return False
        except (OSError, IndexError):
            pass
    return True


def test_media_timeout_terminates_the_subprocess_tree(tmp_path):
    child_pid_path = tmp_path / "child.pid"
    child_code = "import time; time.sleep(60)"
    parent_code = (
        "import subprocess,sys,time;"
        f"child=subprocess.Popen([sys.executable,'-c',{child_code!r}]);"
        f"open({str(child_pid_path)!r},'w',encoding='ascii').write(str(child.pid));"
        "time.sleep(60)"
    )
    with pytest.raises(MediaToolError) as error:
        run_media_command(Path(sys.executable), ["-c", parent_code], timeout=1)
    assert error.value.code == "media_timeout"
    child_pid = int(child_pid_path.read_text(encoding="ascii"))
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and _pid_is_running(child_pid):
        time.sleep(0.05)
    assert not _pid_is_running(child_pid)


def test_ffprobe_rejects_network_protocol_before_connecting():
    probe = ffprobe_path(Settings(app_env="test"))
    if probe is None:
        pytest.skip("FFprobe is not configured in this environment.")
    assert SAFE_PROTOCOLS == "file"
    result = run_media_command(
        probe,
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            SAFE_PROTOCOLS,
            "-i",
            "http://127.0.0.1:9/unreachable",
            "-show_format",
        ],
        timeout=5,
    )
    assert result.returncode != 0
    assert b"whitelist" in result.stderr.lower()
