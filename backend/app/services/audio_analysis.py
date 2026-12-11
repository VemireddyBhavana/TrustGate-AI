import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from app.analysis.audio.media import AudioFailure, decode_pcm, measure_acoustics, read_pcm
from app.analysis.audio.speech import LocalSpeech
from app.analysis.preprocess import PRIVATE, URL, normalize
from app.analysis.rules import CREDENTIAL
from app.analysis.scanner import Scanner
from app.core.config import BACKEND_DIR, Settings
from app.schemas.audio import AnalysisOptions, AudioAnalysisResult, Transcription
from app.schemas.messages import MessageInput, TextResult

SPOKEN_OTP = re.compile(r"\bo[.\s-]*t[.\s-]*p\b", re.I)
SENSITIVE_WORDING = re.compile(
    rf"\b{CREDENTIAL}\b|ओ\s*टी\s*पी|पासवर्ड|पिन|ఓ\s*టీ\s*పీ|పాస్\s*వర్డ్|పిన్", re.I
)
NUMBER_WORDS = re.compile(
    r"(?i)(?<!\w)(?:(?:zero|one|two|three|four|five|six|seven|eight|nine|oh)"
    r"[\s,.-]+){3,}(?:zero|one|two|three|four|five|six|seven|eight|nine|oh)\b"
)


def transcript_evidence(
    scanner: Scanner, transcription: Transcription, hint: str
) -> TextResult | None:
    plain = normalize(" ".join(item.text for item in transcription.segments))[:8000]
    if not plain:
        transcription.segments = []
        return None
    comparable = SPOKEN_OTP.sub("OTP", plain)
    result = scanner.analyze(
        MessageInput(source="sms", text=comparable, languageHint=hint), classify_sms=False
    )
    private = result.credentialDisclosure or SENSITIVE_WORDING.search(comparable)
    if private:
        # Values can be transcribed in a later segment or as individual words.
        transcription.segments = []
        transcription.transcript = "[Transcript withheld because it mentions credentials.]"
        result.amounts, result.candidateAmountMinor, result.amountAmbiguous = [], None, False
    else:
        for segment in transcription.segments:
            normalized = normalize(segment.text)
            without_links = URL.sub("[link redacted]", normalized)
            segment.text = NUMBER_WORDS.sub(
                "[number redacted]", PRIVATE.sub("[private value redacted]", without_links)
            )[:8000]
        transcription.transcript = " ".join(s.text for s in transcription.segments)[:8000]
    for signal in result.signals:
        signal.evidence, signal.start, signal.end = "Matched wording in transcript", None, None
    for amount in result.amounts:
        amount.evidence = "Candidate INR amount in transcript"
    return result


class AudioAnalyzer:
    def __init__(self, settings: Settings, scanner: Scanner):
        self.settings = settings
        self.scanner = scanner
        self.workspace = settings.audio_scratch_path.resolve()
        self.ffmpeg = self.find_tool(settings.audio_ffmpeg_path, "ffmpeg")
        self.ffprobe = self.find_tool(settings.audio_ffprobe_path, "ffprobe")
        variant = settings.audio_speech_variant
        model = settings.audio_model_path or BACKEND_DIR.parent / ".local" / "audio-model" / variant
        self.speech = LocalSpeech(model, variant) if settings.enable_audio_analysis else None
        if settings.enable_audio_analysis:
            self.workspace.mkdir(mode=0o700, parents=True, exist_ok=True)

    @staticmethod
    def find_tool(configured, name):
        value = configured or shutil.which(name)
        if not value:
            return None
        path = Path(value).resolve()
        return path if path.is_file() else None

    def availability(self):
        tools_available = self.ffmpeg is not None and self.ffprobe is not None
        if not self.settings.enable_audio_analysis:
            reason = "Audio analysis is disabled in local settings."
        elif not tools_available:
            reason = "Local FFmpeg and FFprobe are required for audio decoding."
        else:
            reason = None
        speech_available = self.speech is not None and self.speech.reason is None
        return {
            "status": "unavailable" if reason else "available",
            "reason": reason,
            "formats": ["wav"],
            "maxBytes": self.settings.audio_max_bytes,
            "maxDurationSeconds": self.settings.audio_max_seconds,
            "decoder": {"status": "available" if tools_available else "unavailable"},
            "transcription": {
                "status": "available" if speech_available and not reason else "unavailable",
                "reason": reason or (self.speech.reason if self.speech else None),
            },
            "syntheticVoice": {
                "status": "unavailable",
                "reason": ("No validated synthetic-voice checkpoint is configured."),
            },
        }

    def analyze_audio_file(
        self, validated_local_audio_path: Path, options: AnalysisOptions
    ) -> AudioAnalysisResult:
        if (
            not self.settings.enable_audio_analysis
            or self.ffmpeg is None
            or self.ffprobe is None
            or self.speech is None
        ):
            raise AudioFailure(503, "audio_unavailable", "Local audio decoding is unavailable.")
        path = validated_local_audio_path.resolve()
        if (
            validated_local_audio_path.is_symlink()
            or not path.is_relative_to(self.workspace)
            or not path.is_file()
        ):
            raise AudioFailure(422, "audio_input_path", "Audio must be in private local storage.")
        pcm = read_pcm(path, self.settings.audio_max_bytes, self.settings.audio_max_seconds)
        with TemporaryDirectory(prefix="decode-", dir=self.workspace) as scratch:
            if getattr(self.settings, "video_shared_storage", False):
                from app.analysis.video.storage import ensure_video_directory

                ensure_video_directory(Path(scratch), shared_group=True)
            work = Path(scratch)
            meta, samples = decode_pcm(
                pcm, work, self.ffmpeg, self.ffprobe, self.settings.audio_max_seconds
            )
            features, quality = measure_acoustics(samples, pcm)
            if max(abs(int(samples.min())), abs(int(samples.max()))) < 16:
                speech = Transcription(status="not_evaluated", reason="Too little audible signal.")
            else:
                speech = self.speech.transcribe(
                    samples, work, options.language_hint, meta.durationSeconds
                )
        text = transcript_evidence(self.scanner, speech, options.language_hint)
        return AudioAnalysisResult(
            metadata=meta,
            acoustic=features,
            qualityFindings=quality,
            transcription=speech,
            textAnalysis=text,
            coverage="usable"
            if speech.status == "available" and text and text.language == "en"
            else "limited",
            limitations=[
                "Transcript mistakes can change the detected wording or amount.",
                "Acoustic measurements describe the recording. Verify the caller independently.",
                "Synthetic-voice classification and speaker identity are unavailable.",
            ],
        )
