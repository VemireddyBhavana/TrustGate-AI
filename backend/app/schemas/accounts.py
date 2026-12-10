import re
from typing import Literal

from email_validator import validate_email
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

COMMON_PASSWORDS = frozenset(
    {
        "passwordpassword",
        "passwordpasswordpassword",
        "password123456789",
        "123456789012345",
        "qwertyuiopasdfgh",
        "correcthorsebatterystaple",
        "iloveyouiloveyou",
        "letmeinletmeinletmein",
        "administrator123",
    }
)
Locale = Literal["en", "te", "hi"]
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class PasswordInput(StrictInput):
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("password")
    @classmethod
    def password_size(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) > 512:
            raise ValueError("Password exceeds the byte limit.")
        return value


class LoginInput(PasswordInput):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        # The login identifier preserves local-part case and lowercases the domain.
        return validate_email(value.strip(), check_deliverability=False).normalized


def display_name(value: str) -> str:
    clean = value.strip()
    if not clean or not clean.isprintable():
        raise ValueError("Enter a printable display name.")
    return clean


class RegistrationInput(LoginInput):
    displayName: str = Field(min_length=1, max_length=80)
    locale: Locale = "en"

    @field_validator("displayName")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return display_name(value)

    @model_validator(mode="after")
    def account_policy(self):
        password = self.password.get_secret_value()
        if (
            len(password) < 15
            or len(set(password)) == 1
            or password.casefold().strip() in COMMON_PASSWORDS
        ):
            raise ValueError("Use a less common passphrase of at least 15 characters.")
        return self


class EmailInput(StrictInput):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return validate_email(value.strip(), check_deliverability=False).normalized


class TokenInput(StrictInput):
    token: SecretStr = Field(min_length=43, max_length=43)

    @field_validator("token")
    @classmethod
    def validate_token(cls, value: SecretStr) -> SecretStr:
        if not TOKEN_PATTERN.fullmatch(value.get_secret_value()):
            raise ValueError("Invalid token format.")
        return value


def new_passphrase(value: SecretStr) -> SecretStr:
    password = value.get_secret_value()
    if len(password.encode("utf-8")) > 512:
        raise ValueError("Password exceeds the byte limit.")
    if (
        len(password) < 15
        or len(set(password)) == 1
        or password.casefold().strip() in COMMON_PASSWORDS
    ):
        raise ValueError("Use a less common passphrase of at least 15 characters.")
    return value


class PasswordResetInput(TokenInput):
    newPassword: SecretStr = Field(min_length=15, max_length=128)

    @field_validator("newPassword")
    @classmethod
    def validate_new_password(cls, value: SecretStr) -> SecretStr:
        return new_passphrase(value)


class PasswordChangeInput(StrictInput):
    newPassword: SecretStr = Field(min_length=15, max_length=128)

    @field_validator("newPassword")
    @classmethod
    def validate_new_password(cls, value: SecretStr) -> SecretStr:
        return new_passphrase(value)


class ProfileUpdate(StrictInput):
    displayName: str | None = Field(default=None, min_length=1, max_length=80)
    locale: Locale | None = None
    securityAlertsEnabled: bool | None = None

    @model_validator(mode="after")
    def allowed_changes(self):
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set
        ):
            raise ValueError("Supply at least one profile field without null values.")
        if self.displayName is not None:
            self.displayName = display_name(self.displayName)
        return self
