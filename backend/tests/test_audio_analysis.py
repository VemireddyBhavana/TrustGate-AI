import shutil
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

from app.analysis.audio.media import PCM, AudioFailure, measure_acoustics, read_pcm, run_child
from app.analysis.scanner import Scanner
from app.core.config import Settings
from app.schemas.audio import AnalysisOptions, SpeechSegment, Transcription
from app.services.audio_analysis import AudioAnalyzer, transcript_evidence


def wav_bytes(samples):
    from io import BytesIO

    out = BytesIO()
    with wave.open(out, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(samples.astype("<i2").tobytes())
    return out.getvalue()


@pytest.fixture
def tone():
    return (np.sin(2 * np.pi * 440 * np.arange(16000) / 16000) * 12000).astype("<i2")


def test_acoustic_results_for_measured_tone_and_silence(tone):
    result, warnings = measure_acoustics(tone, PCM(1, 16000, tone.tobytes()))
    assert result.rmsDbfs == pytest.approx(-11.737, abs=0.02)
    assert result.spectralCentroidHz == pytest.approx(440, abs=1)
    assert result.zeroCrossingRate == pytest.approx(880 / 16000, abs=0.001)
    assert result.silenceRatio == result.clippingRatio == 0 and not warnings
    silent = np.zeros(16000, dtype="<i2")
    result, warnings = measure_acoustics(silent, PCM(1, 16000, silent.tobytes()))
    assert result.spectralCentroidHz is None
    assert result.silenceRatio == 1 and "silent_or_very_quiet" in warnings


def test_checked_pcm_rejects_truncation_trailing_content_size_and_duration(tmp_path, tone):
    path = tmp_path / "input.wav"
    blob = wav_bytes(tone)
    path.write_bytes(blob)
    assert read_pcm(path, len(blob), 1).frames == 16000
    with pytest.raises(AudioFailure, match="file size"):
        read_pcm(path, len(blob) - 1, 1)
    with pytest.raises(AudioFailure, match="duration"):
        read_pcm(path, len(blob), 0)
    for payload in (blob[:-1], blob + b"unexpected", b"<html>benign fixture</html>"):
        path.write_bytes(payload)
        with pytest.raises(AudioFailure, match="PCM WAV"):
            read_pcm(path, len(blob) + 100, 1)


def test_subprocess_timeout_discards_internal_diagnostics(tmp_path):
    with pytest.raises(AudioFailure) as timeout:
        run_child([sys.executable, "-c", "import time; time.sleep(10)"], tmp_path, 1)
    assert timeout.value.code == "audio_decode_timeout"


def test_transcript_privacy_is_applied_before_persistence(tmp_path):
    scanner = Scanner(tmp_path / "missing-sms-model.json")
    speech = Transcription(
        status="available",
        reason="fixture",
        segments=[
            SpeechSegment(startSeconds=0, endSeconds=1, text="Please send your O T P."),
            SpeechSegment(
                startSeconds=1, endSeconds=2, text="A synthetic code one two three four."
            ),
        ],
    )
    result = transcript_evidence(scanner, speech, "en")
    assert result.credentialDisclosure and result.modelEvidence.status == "not_evaluated"
    assert speech.segments == [] and "withheld" in speech.transcript
    assert "one two three" not in speech.model_dump_json()
    assert "one two three" not in result.model_dump_json()


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="Requires FFmpeg"
)
def test_real_decode_offline_fallback_and_cleanup(tmp_path, tone):
    settings = Settings(
        enable_audio_analysis=True,
        audio_scratch_path=tmp_path / "private",
        audio_model_path=tmp_path / "missing",
    )
    analyzer = AudioAnalyzer(settings, Scanner(settings.scam_model_path))
    path = analyzer.workspace / "input.wav"
    path.write_bytes(wav_bytes(tone))
    result = analyzer.analyze_audio_file(path, AnalysisOptions())
    assert result.metadata.durationSeconds == 1 and result.metadata.codec == "pcm_s16le"
    assert result.transcription.status == result.syntheticVoice.status == "unavailable"
    assert result.textAnalysis is None
    assert list(analyzer.workspace.iterdir()) == [path]
    outside = tmp_path / "outside.wav"
    outside.write_bytes(path.read_bytes())
    with pytest.raises(AudioFailure, match="private local storage"):
        analyzer.analyze_audio_file(outside, AnalysisOptions())


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="Requires FFmpeg"
)
def test_real_decode_silence_uses_no_speech_evidence(tmp_path):
    settings = Settings(
        enable_audio_analysis=True,
        audio_scratch_path=tmp_path,
        audio_model_path=Path(tmp_path / "missing"),
    )
    analyzer = AudioAnalyzer(settings, Scanner(settings.scam_model_path))
    path = analyzer.workspace / "input.wav"
    path.write_bytes(wav_bytes(np.zeros(16000)))
    result = analyzer.analyze_audio_file(path, AnalysisOptions())
    assert result.transcription.status == "not_evaluated"
    assert result.transcription.transcript is None and result.coverage == "limited"
