"""Shared error classification, secret redaction, and retry helpers for Sarvam AI clients."""

from __future__ import annotations

import asyncio
import httpx


def sanitize_secret(message: str, secret: str) -> str:
    """Ensure subscription keys never appear in logs or error messages."""
    if secret:
        message = message.replace(secret, "***REDACTED***")
    return message[:300]


def classify_http_status(status_code: int) -> str:
    if status_code in {401, 403}:
        return "auth_error"
    if status_code == 429:
        return "rate_limited"
    if status_code == 400 or status_code == 422:
        return "invalid_request"
    if status_code >= 500:
        return "upstream_error"
    return "api_error"


def is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def classify_exception(exc: Exception) -> str:
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, httpx.RequestError):
        return "network_error"
    return "api_error"
