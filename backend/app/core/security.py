"""Security dependencies for administrative endpoints (Module 13)."""

from __future__ import annotations

import secrets
from typing import Optional

from fastapi import Header, HTTPException, status

from app.core.config import get_settings


def require_admin_api_key(
    x_admin_api_key: Optional[str] = Header(default=None, alias="X-Admin-API-Key"),
    authorization: Optional[str] = Header(default=None),
) -> None:
    """Enforce ADMIN_API_KEY when configured in environment settings."""
    configured = (get_settings().admin_api_key or "").strip()
    if not configured:
        return

    token = (x_admin_api_key or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if not token or not secrets.compare_digest(token, configured):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing administrative API key.",
        )
