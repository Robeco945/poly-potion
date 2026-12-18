"""Small shared API error type."""

from __future__ import annotations


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str | None = None):
        self.status = status
        self.code = code
        self.message = message or code
        super().__init__(message or code)
