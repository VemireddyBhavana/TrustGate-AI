from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.accounts import StrictInput


class ExplanationInput(StrictInput):
    incidentId: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    consent: bool
    question: str | None = Field(default=None, max_length=500)
    language: Literal["en", "hi", "te"] = "en"

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class GeneratedExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=1, max_length=300)
    explanation: str = Field(min_length=1, max_length=900)
    nextSteps: list[str] = Field(min_length=1, max_length=3)

    @field_validator("nextSteps")
    @classmethod
    def bound_next_steps(cls, value: list[str]) -> list[str]:
        if any(not item.strip() or len(item) > 180 for item in value):
            raise ValueError("Each next step must be concise and non-empty.")
        return [item.strip() for item in value]
