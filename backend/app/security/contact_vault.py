import base64
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


class ContactVault:
    """Encrypt fictional contact labels and demo destinations at rest."""

    def __init__(self, digest_secret: str):
        self._key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"TrustGate-AI-contact-vault-v1",
            info=b"demo-contact-destination-encryption",
        ).derive(digest_secret.encode())

    @staticmethod
    def _aad(owner_id: str, contact_id: str, field: str) -> bytes:
        return f"trustgate-contact:v1:{owner_id}:{contact_id}:{field}".encode()

    def encrypt(self, owner_id: str, contact_id: str, field: str, value: str) -> str:
        nonce = os.urandom(12)
        encrypted = AESGCM(self._key).encrypt(
            nonce, value.encode(), self._aad(owner_id, contact_id, field)
        )
        return base64.urlsafe_b64encode(nonce + encrypted).decode().rstrip("=")

    def decrypt(self, owner_id: str, contact_id: str, field: str, value: str) -> str:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        return (
            AESGCM(self._key)
            .decrypt(raw[:12], raw[12:], self._aad(owner_id, contact_id, field))
            .decode()
        )
