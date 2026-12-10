from pathlib import Path

from app.analysis.video.deepfake_detection import evaluate_visual_model
from app.analysis.video.frame_extraction import sample_timestamps
from app.analysis.video.metadata import extract_metadata
from app.analysis.video.validation import VideoRejected, validate_probed_video
from app.core.config import Settings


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
