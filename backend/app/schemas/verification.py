import re
from typing import Literal

from pydantic import Field, SecretStr, StrictBool, field_validator

from app.schemas.accounts import StrictInput
from app.schemas.financial import Identifier

DemoDestination = Literal[
    "contact-01@demo.invalid",
    "contact-02@demo.invalid",
    "contact-03@demo.invalid",
    "contact-04@demo.invalid",
]
CONSENT_VERSION = 1
CAPABILITY = re.compile(r"^[A-Za-z0-9_-]{43}$")


class ContactInput(StrictInput):
    displayName: str = Field(min_length=1, max_length=60)
    channel: Literal["email"]
    destination: str = Field(min_length=3, max_length=254)
    invitationAuthorized: StrictBool = False

    @field_validator("destination")
    @classmethod
    def clean_destination(cls, value: str) -> str:
        return value.strip()

    @field_validator("displayName")
    @classmethod
    def clean_name(cls, value: str) -> str:
        clean = " ".join(value.split())
        if not clean or not any(char.isalpha() for char in clean):
            raise ValueError("Enter a contact display name.")
        if any(not (char.isalpha() or char in " .'-’") for char in clean):
            raise ValueError("Use letters and ordinary name punctuation.")
        return clean


class ContactReplacementInput(ContactInput):
    expectedVersion: int = Field(strict=True, ge=1)


class VerificationStartInput(StrictInput):
    contactId: Identifier
    expectedContactVersion: int = Field(strict=True, ge=1)
    expectedTransactionVersion: int = Field(strict=True, ge=1)


class VerificationProof(StrictInput):
    requestId: Identifier
    token: SecretStr = Field(min_length=43, max_length=43)

    @field_validator("token")
    @classmethod
    def valid_token(cls, value: SecretStr) -> SecretStr:
        if not CAPABILITY.fullmatch(value.get_secret_value()):
            raise ValueError("Invalid capability.")
        return value


class EnrollmentResponse(VerificationProof):
    decision: Literal["accept", "decline"]
    consentVersion: int = Field(strict=True, ge=1, le=CONSENT_VERSION)


class IncidentResponse(VerificationProof):
    decision: Literal["confirm", "deny"]
