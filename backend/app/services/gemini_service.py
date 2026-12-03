"""Reusable Google Gemini AI service with timeout, retry, rate-limit, and error handling."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

try:
    from google import genai
    from google.genai import types
except ImportError:  # pragma: no cover - handled gracefully if SDK missing
    genai = None  # type: ignore[assignment]
    types = None  # type: ignore[assignment]

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class GeminiResult:
    """Structured result returned by GeminiService."""

    ok: bool
    text: str = ""
    model: str = ""
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    parsed_json: Optional[Dict[str, Any]] = None


class GeminiService:
    """Wrapper around the official google-genai SDK with resilient fallbacks."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings or get_settings()
        self._api_key = (self._settings.gemini_api_key or "").strip()
        self._model = self._settings.gemini_model
        self._timeout = float(self._settings.gemini_timeout_seconds)
        self._max_retries = max(0, int(self._settings.gemini_max_retries))
        self._client = None

        if self._api_key and genai is not None:
            self._client = genai.Client(api_key=self._api_key)

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._client is not None)

    @property
    def model_name(self) -> str:
        return self._model

    def _sanitize_error(self, exc: Exception) -> str:
        """Ensure API key never leaks in error messages."""
        msg = str(exc)
        if self._api_key:
            msg = msg.replace(self._api_key, "***REDACTED***")
        return msg[:300]

    @staticmethod
    def _classify_error(message: str) -> str:
        lower = message.lower()
        if "429" in lower or "resource_exhausted" in lower or "rate limit" in lower or "quota" in lower:
            return "rate_limited"
        if "timeout" in lower or "timed out" in lower or "deadline" in lower:
            return "timeout"
        if "api key" in lower or "unauthorized" in lower or "403" in lower or "401" in lower:
            return "auth_error"
        return "api_error"

    def _build_contents(
        self, prompt: str, history: Optional[List[Dict[str, str]]] = None
    ) -> Any:
        if types is None:
            return prompt

        contents: List[Any] = []
        for turn in history or []:
            role = "model" if turn.get("role") == "assistant" else "user"
            text = (turn.get("content") or "").strip()
            if text:
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=prompt)]))
        return contents

    async def generate_text(
        self,
        *,
        system_instruction: str,
        prompt: str,
        history: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.4,
        response_mime_type: Optional[str] = None,
    ) -> GeminiResult:
        """Call Gemini asynchronously with timeout, retries, and clean error reporting."""
        if not self._api_key:
            return GeminiResult(
                ok=False,
                model=self._model,
                error_code="missing_api_key",
                error_message="GEMINI_API_KEY is not configured.",
            )
        if genai is None or types is None or self._client is None:
            return GeminiResult(
                ok=False,
                model=self._model,
                error_code="sdk_unavailable",
                error_message="google-genai SDK is not installed.",
            )

        config_kwargs: Dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": temperature,
        }
        if response_mime_type:
            config_kwargs["response_mime_type"] = response_mime_type

        config = types.GenerateContentConfig(**config_kwargs)
        contents = self._build_contents(prompt, history)

        last_code = "api_error"
        last_msg = "Unknown Gemini error."

        for attempt in range(self._max_retries + 1):
            try:
                response = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=self._model,
                        contents=contents,
                        config=config,
                    ),
                    timeout=self._timeout,
                )
                text = (getattr(response, "text", None) or "").strip()
                if not text:
                    return GeminiResult(
                        ok=False,
                        model=self._model,
                        error_code="empty_response",
                        error_message="Gemini returned an empty response.",
                    )
                return GeminiResult(ok=True, text=text, model=self._model)
            except (asyncio.TimeoutError, TimeoutError):
                last_code = "timeout"
                last_msg = f"Gemini request timed out after {self._timeout:.1f}s."
            except Exception as exc:  # noqa: BLE001
                last_msg = self._sanitize_error(exc)
                last_code = self._classify_error(last_msg)
                if last_code == "auth_error":
                    break

            if attempt < self._max_retries:
                await asyncio.sleep(0.5 * (2**attempt))

        logger.warning("Gemini request failed (%s): %s", last_code, last_msg)
        return GeminiResult(
            ok=False,
            model=self._model,
            error_code=last_code,
            error_message=last_msg,
        )

    async def generate_json(
        self,
        *,
        system_instruction: str,
        prompt: str,
        history: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.3,
    ) -> GeminiResult:
        """Request structured JSON from Gemini and parse it safely."""
        result = await self.generate_text(
            system_instruction=system_instruction,
            prompt=prompt,
            history=history,
            temperature=temperature,
            response_mime_type="application/json",
        )
        if not result.ok:
            return result

        cleaned = result.text.strip()
        # Strip optional markdown code fences if a model still emits them
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()

        try:
            parsed = json.loads(cleaned)
            if not isinstance(parsed, dict):
                return GeminiResult(
                    ok=False,
                    text=result.text,
                    model=self._model,
                    error_code="invalid_json",
                    error_message="Expected JSON object from Gemini.",
                )
            result.parsed_json = parsed
            return result
        except json.JSONDecodeError as exc:
            return GeminiResult(
                ok=False,
                text=result.text,
                model=self._model,
                error_code="invalid_json",
                error_message=f"Failed to parse Gemini JSON response: {exc}",
            )


_gemini_singleton: Optional[GeminiService] = None


def get_gemini_service() -> GeminiService:
    """FastAPI dependency returning a shared GeminiService instance."""
    global _gemini_singleton
    if _gemini_singleton is None:
        _gemini_singleton = GeminiService()
    return _gemini_singleton
