from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.messages import TextResult

LanguageHint = Literal["auto", "en", "hi", "te"]
AnalysisStatus = Literal["available", "unavailable", "inconclusive", "not_evaluated"]


class AnalysisOptions(BaseModel):
    language_hint: LanguageHint = "auto"


class AudioMetadata(BaseModel):
    codec: Literal["pcm_s16le"] = "pcm_s16le"
    sampleRate: int = Field(ge=8000, le=48000)
    channels: int = Field(ge=1, le=2)
    durationSeconds: float = Field(gt=0, le=60)
    normalizedSampleRate: Literal[16000] = 16000


class AcousticFeatures(BaseModel):
    rmsDbfs: float
    silenceRatio: float = Field(ge=0, le=1)
    clippingRatio: float = Field(ge=0, le=1)
    zeroCrossingRate: float = Field(ge=0, le=1)
    spectralCentroidHz: float | None
    spectralBandwidthHz: float | None
    spectralRolloffHz: float | None


class SpeechSegment(BaseModel):
    startSeconds: float = Field(ge=0, le=60)
    endSeconds: float = Field(ge=0, le=60)
    text: str = Field(max_length=8000)


class Transcription(BaseModel):
    status: AnalysisStatus
    reason: str
    transcript: str | None = Field(default=None, max_length=8000)
    segments: list[SpeechSegment] = Field(default_factory=list, max_length=100)
    language: str | None = Field(default=None, pattern=r"^[a-z]{2,3}$")
    languageSource: Literal["detected", "hint"] | None = None
    languageScore: float | None = Field(default=None, ge=0, le=1)
    model: str | None = None
    modelRevision: str | None = None
    inferenceMilliseconds: int | None = Field(default=None, ge=0)


class SyntheticVoice(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    reason: str = "No validated synthetic-voice checkpoint is configured."


class AudioAnalysisResult(BaseModel):
    metadata: AudioMetadata
    acoustic: AcousticFeatures
    qualityFindings: list[str]
    transcription: Transcription
    syntheticVoice: SyntheticVoice = Field(default_factory=SyntheticVoice)
    textAnalysis: TextResult | None = None
    coverage: Literal["usable", "limited"]
    limitations: list[str]


class SavedAudioAnalysis(AudioAnalysisResult):
    id: str
    resultVersion: int


class AudioIncident(BaseModel):
    id: str
    kind: Literal["audio"] = "audio"
    status: Literal["completed"] = "completed"
    source: Literal["audio"] = "audio"
    createdAt: str
    updatedAt: str
    isDemoSeed: Literal[False] = False
    analysisId: str
    preview: str
    indicatorCount: int
    latestAnalysis: SavedAudioAnalysis
