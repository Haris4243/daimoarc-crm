"""Unsubscribe token generation and validation."""
import hmac
import hashlib
import base64
import time
from dataclasses import dataclass
from typing import Optional

from itsdangerous import TimestampSigner, BadSignature, SignatureExpired


@dataclass
class UnsubscribeToken:
    """Parsed unsubscribe token."""
    email: str
    entity_id: str  # company_id or contact_id
    timestamp: int
    valid: bool = True
    error: Optional[str] = None


class UnsubscribeManager:
    """Manages unsubscribe tokens with HMAC signing."""

    def __init__(
        self,
        secret: str,
        max_age_days: int = 30,
    ):
        self.secret = secret.encode()
        self.max_age_seconds = max_age_days * 24 * 60 * 60
        self.signer = TimestampSigner(secret)

    def generate_token(self, entity_id: str, email: str) -> str:
        """
        Generate signed unsubscribe token.

        Token format: base64(entity_id|email|timestamp|signature)
        """
        timestamp = int(time.time())
        payload = f"{entity_id}|{email}|{timestamp}"

        # Sign with HMAC-SHA256
        signature = hmac.new(
            self.secret,
            payload.encode(),
            hashlib.sha256
        ).digest()

        # Combine payload + signature
        token_data = payload + "|" + base64.urlsafe_b64encode(signature).decode().rstrip("=")

        # Encode as URL-safe base64
        encoded = base64.urlsafe_b64encode(token_data.encode()).decode().rstrip("=")
        return encoded

    def validate_token(self, token: str) -> UnsubscribeToken:
        """
        Validate unsubscribe token.

        Returns:
            UnsubscribeToken with parsed data and validity
        """
        try:
            # Decode base64
            padded = token + "=" * (-len(token) % 4)
            decoded = base64.urlsafe_b64decode(padded).decode()

            # Split parts
            parts = decoded.split("|")
            if len(parts) != 4:
                return UnsubscribeToken(
                    email="", entity_id="", timestamp=0,
                    valid=False, error="Invalid token format"
                )

            entity_id, email, timestamp_str, signature_b64 = parts
            timestamp = int(timestamp_str)

            # Verify signature
            payload = f"{entity_id}|{email}|{timestamp}"
            expected_signature = hmac.new(
                self.secret,
                payload.encode(),
                hashlib.sha256
            ).digest()
            expected_b64 = base64.urlsafe_b64encode(expected_signature).decode().rstrip("=")

            if not hmac.compare_digest(signature_b64, expected_b64):
                return UnsubscribeToken(
                    email=email, entity_id=entity_id, timestamp=timestamp,
                    valid=False, error="Invalid signature"
                )

            # Check expiry
            now = time.time()
            if now - timestamp > self.max_age_seconds:
                return UnsubscribeToken(
                    email=email, entity_id=entity_id, timestamp=timestamp,
                    valid=False, error="Token expired"
                )

            return UnsubscribeToken(
                email=email,
                entity_id=entity_id,
                timestamp=timestamp,
                valid=True,
            )

        except Exception as e:
            return UnsubscribeToken(
                email="", entity_id="", timestamp=0,
                valid=False, error=f"Token parsing failed: {e}"
            )

    # Alternative using itsdangerous (simpler but less control)
    def generate_token_signed(self, entity_id: str, email: str) -> str:
        """Generate token using itsdangerous TimestampSigner."""
        payload = f"{entity_id}|{email}"
        return self.signer.sign(payload).decode()

    def validate_token_signed(self, token: str, max_age: Optional[int] = None) -> UnsubscribeToken:
        """Validate itsdangerous-signed token."""
        max_age = max_age or self.max_age_seconds
        try:
            payload = self.signer.unsign(token, max_age=max_age).decode()
            entity_id, email = payload.split("|", 1)
            return UnsubscribeToken(
                email=email,
                entity_id=entity_id,
                timestamp=int(time.time()),  # itsdangerous doesn't expose timestamp directly
                valid=True,
            )
        except SignatureExpired:
            return UnsubscribeToken(
                email="", entity_id="", timestamp=0,
                valid=False, error="Token expired"
            )
        except BadSignature:
            return UnsubscribeToken(
                email="", entity_id="", timestamp=0,
                valid=False, error="Invalid signature"
            )
        except Exception as e:
            return UnsubscribeToken(
                email="", entity_id="", timestamp=0,
                valid=False, error=f"Token parsing failed: {e}"
            )


# Default instance using env var
import os

_default_manager: Optional[UnsubscribeManager] = None


def get_unsubscribe_manager() -> UnsubscribeManager:
    """Get or create default unsubscribe manager."""
    global _default_manager
    if _default_manager is None:
        secret = os.getenv("UNSUBSCRIBE_TOKEN_SECRET", "change_me_to_random_secret")
        _default_manager = UnsubscribeManager(secret)
    return _default_manager


def generate_unsubscribe_token(entity_id: str, email: str) -> str:
    """Generate unsubscribe token using default manager."""
    return get_unsubscribe_manager().generate_token(entity_id, email)


def validate_unsubscribe_token(token: str) -> UnsubscribeToken:
    """Validate unsubscribe token using default manager."""
    return get_unsubscribe_manager().validate_token(token)