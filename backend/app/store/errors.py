"""Errors of the format-2 store. Every error carries a stable code (the client translates it),
a Russian fallback message, an HTTP status and parameters (ids/names, never file paths)."""

from __future__ import annotations

from typing import Any


class StoreError(Exception):
    status = 400

    def __init__(self, code: str, message: str, **params: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.params = code, message, params

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "params": self.params}}


class NotFound(StoreError):
    status = 404


class Conflict(StoreError):
    status = 409


class Invalid(StoreError):
    status = 422


class Gated(StoreError):
    """A module owned by another agent (engine, publish, views, validate) is not present yet."""
    status = 501


class StoreFormatError(RuntimeError):
    """The file named tablebound2.db is not a format-2 store (or is newer than this program)."""
