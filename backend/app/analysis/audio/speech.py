import hashlib
import importlib.util
import json
import sys
import unicodedata
from pathlib import Path

from pydantic import ValidationError

from app.analysis.audio.media import AudioFailure, run_child
from app.schemas.audio import Transcription

TOKENIZER_FILES = {
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
MODELS = {
    "base": {
        "revision": "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
        "bytes": 147_882_941,
        "files": TOKENIZER_FILES
        | {
            "config.json": "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
            "model.bin": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
        },
    },
    "small": {
        "revision": "536b0662742c02347bc0e980a01041f333bce120",
        "bytes": 486_212_372,
        "files": TOKENIZER_FILES
        | {
            "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
            "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
        },
    },
}


def expected_script(language, segments):
    scripts = {"hi": "DEVANAGARI", "te": "TELUGU"}
    script = scripts.get(language)
    if not script:
        return language == "en"
    letters = [char for part in segments for char in part["text"] if char.isalpha()]
    return sum(script in unicodedata.name(char, "") for char in letters) >= max(1, len(letters) / 2)


class LocalSpeech:
    def __init__(self, model_path: Path, variant: str):
        self.path = model_path.resolve()
        self.manifest = MODELS[variant]
        self.metadata = {
            "model": f"Systran/faster-whisper-{variant}",
            "modelRevision": self.manifest["revision"],
        }
        self.reason = self.verify()

    def verify(self):
        if importlib.util.find_spec("faster_whisper") is None:
            return "The local speech dependencies are unavailable."
        try:
            for name, expected in self.manifest["files"].items():
                path = self.path / name
                if path.is_symlink() or path.stat().st_size > self.manifest["bytes"]:
                    return "The speech artifact failed its integrity check."
                with path.open("rb") as artifact:
                    if hashlib.file_digest(artifact, "sha256").hexdigest() != expected:
                        return "The speech artifact failed its integrity check."
        except OSError:
            return "The pinned speech artifact is unavailable."
        return None

    def transcribe(self, samples, directory: Path, hint: str, duration: float) -> Transcription:
        if self.reason:
            return Transcription(status="unavailable", reason=self.reason)
        pcm = directory / "speech.pcm"
        pcm.write_bytes(samples.tobytes())
        try:
            raw = run_child(
                [
                    sys.executable,
                    "-I",
                    str(Path(__file__).with_name("speech_worker.py").resolve()),
                    str(self.path),
                    str(pcm),
                    hint,
                ],
                directory,
                70,
            )
            result = json.loads(raw)
            segments = result["segments"]
            for segment in segments:
                segment["startSeconds"] = round(max(0.0, min(segment["startSeconds"], duration)), 3)
                segment["endSeconds"] = round(max(0.0, min(segment["endSeconds"], duration)), 3)
            score = result["languageScore"]
            language = result["language"]
            uncertain = (
                not segments
                or (score is not None and score < 0.45)
                or result["uncertainSegments"]
                or not expected_script(language, segments)
            )
            return Transcription(
                status="inconclusive" if uncertain else "available",
                reason="Speech or language was uncertain."
                if uncertain
                else "Local inference finished.",
                language=language,
                languageScore=score,
                languageSource="detected" if hint == "auto" else "hint",
                inferenceMilliseconds=result["inferenceMilliseconds"],
                segments=segments,
                **self.metadata,
            )
        except AudioFailure as error:
            if error.code == "audio_decode_timeout":
                return Transcription(
                    status="inconclusive",
                    reason="Speech inference timed out.",
                    **self.metadata,
                )
        except (ValueError, KeyError, TypeError, ValidationError):
            pass
        return Transcription(
            status="unavailable",
            reason="The local speech runtime did not return a usable result.",
            **self.metadata,
        )
