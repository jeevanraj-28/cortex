"""Token authentication and permission management for Cortex HTTP API (§F.9.4).

Manages 32-byte URL-safe authentication token generated into ``var/api_token``
with owner-only permissions and constant-time verification.
"""
from __future__ import annotations

import hmac
import os
import secrets
import stat
from pathlib import Path

__all__ = ["TokenManager"]

_TOKEN_BYTE_LENGTH = 32


class TokenManager:
    """Manages the local API authorization token lifecycle and permissions."""

    def __init__(self, token_path: Path) -> None:
        self._token_path = token_path
        self._token: str | None = None

    @property
    def token_path(self) -> Path:
        return self._token_path

    def get_or_create_token(self) -> str:
        """Load the existing token or securely generate a new 32-byte URL-safe token."""
        if self._token is not None:
            return self._token

        if self._token_path.exists():
            # Enforce restrictive permissions
            self.enforce_permissions()
            token_str = self._token_path.read_text(encoding="utf-8").strip()
            if token_str:
                self._token = token_str
                return self._token

        # Generate new token
        self._token_path.parent.mkdir(parents=True, exist_ok=True)
        new_token = secrets.token_urlsafe(_TOKEN_BYTE_LENGTH)
        self._token_path.write_text(new_token, encoding="utf-8")
        self.enforce_permissions()
        self._token = new_token
        return self._token

    def enforce_permissions(self) -> None:
        """Enforce owner-only permissions on the token file (0600 on POSIX)."""
        if not self._token_path.exists():
            return
        if os.name != "nt":
            try:
                os.chmod(self._token_path, stat.S_IRUSR | stat.S_IWUSR)
            except Exception:
                pass

    def has_valid_permissions(self) -> bool:
        """Check if token file exists and has owner-only permissions."""
        if not self._token_path.exists():
            return False
        if os.name != "nt":
            try:
                mode = stat.S_IMODE(self._token_path.stat().st_mode)
                # Ensure no group or other read/write/execute bits are set
                return (mode & 0o077) == 0
            except Exception:
                return False
        return True

    def verify_token(self, provided_token: str | None) -> bool:
        """Constant-time token verification using hmac.compare_digest."""
        if not provided_token:
            return False
        expected = self.get_or_create_token()
        return hmac.compare_digest(provided_token.strip(), expected.strip())
