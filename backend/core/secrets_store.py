"""Bí mật (token Lichess, API key của M12) lưu trong Windows Credential Manager qua ``keyring``.

Không bao giờ ghi bí mật vào DB hay log. API chỉ trả về việc đã có bí mật hay chưa.
"""

from __future__ import annotations

import contextlib
from typing import Protocol

SERVICE = "ChessCoach"
LICHESS_TOKEN = "lichess_token"


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str | None) -> None: ...


class KeyringStore:
    def __init__(self, service: str = SERVICE) -> None:
        self._service = service

    def get(self, name: str) -> str | None:
        import keyring

        return keyring.get_password(self._service, name)

    def set(self, name: str, value: str | None) -> None:
        import keyring
        import keyring.errors

        if value:
            keyring.set_password(self._service, name, value)
            return
        with contextlib.suppress(keyring.errors.PasswordDeleteError):
            keyring.delete_password(self._service, name)


class MemoryStore:
    """Dùng trong test."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self._data.get(name)

    def set(self, name: str, value: str | None) -> None:
        if value:
            self._data[name] = value
        else:
            self._data.pop(name, None)
