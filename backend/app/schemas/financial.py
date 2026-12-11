import re
import unicodedata
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.schemas.accounts import StrictInput

MAX_PAISE = 100_000_000
Identifier = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{24}$")]
AmountMinor = Annotated[int, Field(strict=True, ge=1, le=MAX_PAISE)]
Method = Literal["simulated_transfer", "simulated_upi", "simulated_qr"]
Purpose = Literal["invoice", "household", "education", "medical", "refund", "other"]
PaymentState = Literal["paused", "ready_for_review", "cancelled", "completed"]
IDD_KEY = r"^[A-Za-z0-9_-]{16,128}$"
DECIMAL_INR = re.compile(
    r"(?:[0-9]{1,9}|[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,2}(?:,[0-9]{2}){1,3},[0-9]{3})"
    r"(?:\.[0-9]{1,2})?"
)


def parse_paise(text: str) -> int:
    if not isinstance(text, str) or len(text) > 24 or not DECIMAL_INR.fullmatch(text):
        raise ValueError("Enter a plain INR amount with at most two decimal places.")
    minor = int(Decimal(text.replace(",", "")) * 100)
    if not 0 < minor <= MAX_PAISE:
        raise ValueError("Amount must be between 1 paise and one million rupees.")
    return minor


def display_name(value: str) -> str:
    clean = " ".join(unicodedata.normalize("NFKC", value).split())
    if (
        not 1 <= len(clean) <= 60
        or not all(char in " .'-’" or unicodedata.category(char)[0] in "LM" for char in clean)
        or not any(char.isalpha() for char in clean)
    ):
        raise ValueError("Use a fictional name with letters and ordinary name punctuation.")
    return clean


def simulator_reference(value: str) -> str:
    clean = value.strip().lower()
    if not re.fullmatch(r"sim-[a-z]{3,16}(?:-[a-z]{1,16})?", clean):
        raise ValueError("Use a fictional sim- reference made of letters, such as sim-demo-shop.")
    return clean


class RecipientInput(StrictInput):
    displayName: str = Field(min_length=1, max_length=60)
    recipientReference: str = Field(min_length=7, max_length=38)
    method: Method

    _name = field_validator("displayName")(display_name)
    _reference = field_validator("recipientReference")(simulator_reference)


class RecipientUpdate(StrictInput):
    expectedVersion: int = Field(strict=True, ge=1)
    displayName: str | None = Field(default=None, min_length=1, max_length=60)
    recipientReference: str | None = Field(default=None, min_length=7, max_length=38)
    method: Method | None = None

    @model_validator(mode="after")
    def validate_changes(self):
        keys = self.model_fields_set - {"expectedVersion"}
        if not keys or any(getattr(self, field) is None for field in keys):
            raise ValueError("Supply at least one recipient field.")
        if self.displayName is not None:
            self.displayName = display_name(self.displayName)
        if self.recipientReference is not None:
            self.recipientReference = simulator_reference(self.recipientReference)
        return self


class VersionInput(StrictInput):
    expectedVersion: int = Field(strict=True, ge=1)


class AssessmentInput(StrictInput):
    sourceIncidentId: Identifier | None = None
    beneficiaryId: Identifier | None = None
    newRecipient: RecipientInput | None = None
    amount: str | None = Field(default=None, max_length=24)
    amountMinor: AmountMinor | None = None
    currency: Literal["INR"]
    purpose: Purpose
    confirmIncidentDetails: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_request(self):
        if (self.beneficiaryId is None) == (self.newRecipient is None):
            raise ValueError("Select one saved or new recipient.")
        if (self.amount is None) == (self.amountMinor is None):
            raise ValueError("Specify exactly one INR amount.")
        if self.sourceIncidentId and not self.confirmIncidentDetails:
            raise ValueError("Confirm the amount and recipient before using a linked message.")
        if self.amount is not None:
            self.amountMinor = parse_paise(self.amount)
        return self


class SimulationInput(StrictInput):
    incidentId: Identifier
    assessmentId: Identifier


class ReviewInput(VersionInput):
    decision: Literal["cancel", "complete"]
