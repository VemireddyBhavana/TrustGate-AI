from __future__ import annotations

import json
import os
import struct
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.schemas.audio import AcousticFeatures, AudioMetadata

if TYPE_CHECKING:
    import numpy as np

SAMPLE_RATE = 16_000
WAV_FILE_TYPES = frozenset({"audio/wav", "audio/wave", "audio/x-wav", "audio/vnd.wave"})


class AudioFailure(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


def invalid_audio():
    return AudioFailure(422, "audio_invalid", "Use a valid 16-bit PCM WAV recording.")


@dataclass(frozen=True)
class PCM:
    channels: int
    rate: int
    data: bytes

    @property
    def frames(self):
        return len(self.data) // (self.channels * 2)


def read_pcm(path: Path, byte_limit: int, max_seconds: int) -> PCM:
    """Check RIFF boundaries and copy only the single supported sample stream."""
    with path.open("rb") as stream:
        blob = stream.read(byte_limit + 1)
    if len(blob) > byte_limit:
        raise AudioFailure(413, "audio_too_large", "The recording exceeds the file size limit.")
    if (
        len(blob) < 44
        or blob[:4] != b"RIFF"
        or blob[8:12] != b"WAVE"
        or int.from_bytes(blob[4:8], "little") != len(blob) - 8
    ):
        raise invalid_audio()
    parameters = samples = None
    position = 12
    chunks = 0
    while position + 8 <= len(blob):
        name, size = struct.unpack_from("<4sI", blob, position)
        start, end = position + 8, position + 8 + size
        position = end + (size & 1)
        chunks += 1
        if position > len(blob) or chunks > 64:
            raise invalid_audio()
        if name == b"fmt ":
            if parameters is not None or size not in {16, 18}:
                raise invalid_audio()
            encoding, channels, rate, throughput, alignment, width = struct.unpack_from(
                "<HHIIHH", blob, start
            )
            if (
                encoding != 1
                or width != 16
                or channels not in {1, 2}
                or not 8_000 <= rate <= 48_000
                or alignment != channels * 2
                or throughput != rate * alignment
                or (size == 18 and blob[end - 2 : end] != b"\x00\x00")
            ):
                raise AudioFailure(415, "audio_unsupported", "Use mono or stereo 16-bit PCM WAV.")
            parameters = (channels, rate)
        elif name == b"data":
            if samples is not None or parameters is None:
                raise invalid_audio()
            samples = blob[start:end]
        elif name not in {b"LIST", b"JUNK", b"bext", b"fact", b"PAD "}:
            raise invalid_audio()
    if position != len(blob) or parameters is None or not samples:
        raise invalid_audio()
    channels, rate = parameters
    if len(samples) % (channels * 2):
        raise invalid_audio()
    pcm = PCM(channels, rate, samples)
    if not rate // 10 <= pcm.frames <= rate * max_seconds:
        raise AudioFailure(422, "audio_duration", "The recording is outside the duration limit.")
    return pcm


def child_environment(workspace: Path) -> dict[str, str]:
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "PATH") if key in os.environ}
    return env | {
        "TEMP": str(workspace),
        "TMP": str(workspace),
        "OMP_NUM_THREADS": "2",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "HF_HUB_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def run_child(args: list[str], workspace: Path, timeout: int) -> bytes:
    try:
        process = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=workspace,
            env=child_environment(workspace),
            timeout=timeout,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise AudioFailure(503, "audio_decode_timeout", "Audio processing took too long.") from None
    except (OSError, subprocess.CalledProcessError):
        raise invalid_audio() from None
    return process.stdout


def decode_pcm(
    pcm: PCM, workspace: Path, ffmpeg: Path, ffprobe: Path, max_seconds: int
) -> tuple[AudioMetadata, np.ndarray]:
    import numpy as np

    sanitized = workspace / "input.wav"
    with wave.open(str(sanitized), "wb") as output:
        output.setparams((pcm.channels, 2, pcm.rate, 0, "NONE", "not compressed"))
        output.writeframes(pcm.data)
    source = ["-protocol_whitelist", "file,pipe", "-f", "wav", "-i", str(sanitized)]
    try:
        probe = json.loads(
            run_child(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    *source,
                    "-show_entries",
                    "stream=codec_name,sample_rate,channels",
                    "-of",
                    "json",
                ],
                workspace,
                8,
            )
        )
        if probe["streams"] != [
            {"codec_name": "pcm_s16le", "sample_rate": str(pcm.rate), "channels": pcm.channels}
        ]:
            raise invalid_audio()
    except (ValueError, KeyError, TypeError):
        raise invalid_audio() from None
    decoded = run_child(
        [
            str(ffmpeg),
            "-hide_banner",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-threads",
            "1",
            "-filter_threads",
            "1",
            *source,
            "-map",
            "0:a:0",
            "-t",
            str(max_seconds),
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-c:a",
            "pcm_s16le",
            "-f",
            "s16le",
            "pipe:1",
        ],
        workspace,
        15,
    )
    if not decoded or len(decoded) % 2 or len(decoded) > SAMPLE_RATE * max_seconds * 2:
        raise invalid_audio()
    return (
        AudioMetadata(
            sampleRate=pcm.rate,
            channels=pcm.channels,
            durationSeconds=pcm.frames / pcm.rate,
        ),
        np.frombuffer(decoded, dtype="<i2"),
    )


def measure_acoustics(samples: np.ndarray, original: PCM) -> tuple[AcousticFeatures, list[str]]:
    import numpy as np

    signal = samples.astype(np.float32) / 32768
    original_signal = np.frombuffer(original.data, dtype="<i2").astype(np.int32)
    windows = np.lib.stride_tricks.sliding_window_view(signal, 400)[::160]
    powers = np.mean(windows**2, axis=1)
    voiced = powers >= 10 ** (-45 / 10)
    silence = float(np.mean(~voiced))
    rms = float(10 * np.log10(max(float(np.mean(signal**2)), 1e-12)))
    clipping = float(np.mean(np.abs(original_signal) >= 32767))
    crossing = float(np.mean(np.signbit(signal[1:]) != np.signbit(signal[:-1])))
    centroid = bandwidth = rolloff = None
    if voiced.any():
        weights = np.abs(np.fft.rfft(windows[voiced] * np.hanning(400))) ** 2
        total = weights.sum(axis=1)
        frequencies = np.fft.rfftfreq(400, 1 / SAMPLE_RATE)
        centers = (weights * frequencies).sum(axis=1) / total
        spreads = ((weights * (frequencies - centers[:, None]) ** 2).sum(axis=1) / total) ** 0.5
        cutoff = (weights.cumsum(axis=1) >= total[:, None] * 0.85).argmax(axis=1)
        centroid, bandwidth, rolloff = map(
            lambda values: round(float(values.mean()), 2), (centers, spreads, frequencies[cutoff])
        )
    notes = []
    if silence >= 0.99:
        notes.append("silent_or_very_quiet")
    elif silence >= 0.75:
        notes.append("mostly_quiet")
    if clipping >= 0.001:
        notes.append("clipping")
    if samples.size < SAMPLE_RATE:
        notes.append("short_recording")
    return (
        AcousticFeatures(
            rmsDbfs=round(rms, 3),
            silenceRatio=round(silence, 5),
            clippingRatio=round(clipping, 5),
            zeroCrossingRate=round(crossing, 5),
            spectralCentroidHz=centroid,
            spectralBandwidthHz=bandwidth,
            spectralRolloffHz=rolloff,
        ),
        notes,
    )
