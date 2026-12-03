"""Sarvam AI Speech-to-Text (STT) service using saaras:v4."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx

from app.core.config import Settings, get_settings
from app.voice.language import detect_language
from app.voice.sarvam_common import (
    classify_exception,
    classify_http_status,
    is_retryable_status,
    sanitize_secret,
)

logger = logging.getLogger(__name__)

SUPPORTED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg", ".webm", ".m4a", ".aac", ".flac"}
SUPPORTED_AUDIO_MIME_PREFIXES = ("audio/", "video/webm", "application/ogg")
MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB safety guard


@dataclass
class SarvamSTTResult:
    ok: bool
    transcript: str = ""
    sarvam_language_code: Optional[str] = None
    detected_language: str = "English"
    tts_language_code: str = "en-IN"
    language_source: str = "default"
    model: str = ""
    latency_ms: float = 0.0
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class SarvamSTTService:
    """Reusable async client for Sarvam AI POST /speech-to-text."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._api_key = (self._settings.sarvam_api_key or "").strip()
        self._base_url = self._settings.sarvam_base_url.rstrip("/")
        self._model = self._settings.sarvam_stt_model
        self._timeout = float(self._settings.sarvam_timeout_seconds)
        self._max_retries = max(0, int(self._settings.sarvam_max_retries))
        self._injected_client = http_client

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    @property
    def model_name(self) -> str:
        return self._model

    @staticmethod
    def validate_audio_input(
        audio_bytes: bytes,
        filename: str,
        content_type: Optional[str] = None,
    ) -> Optional[SarvamSTTResult]:
        """Validate audio format and size locally before calling Sarvam API."""
        if not audio_bytes:
            return SarvamSTTResult(
                ok=False,
                error_code="empty_audio",
                error_message="Uploaded audio file is empty.",
            )
        if len(audio_bytes) > MAX_AUDIO_BYTES:
            return SarvamSTTResult(
                ok=False,
                error_code="audio_too_large",
                error_message="Audio file exceeds the 15 MB limit.",
            )

        ext = Path(filename or "audio.wav").suffix.lower()
        mime = (content_type or "").lower()
        mime_ok = any(mime.startswith(prefix) for prefix in SUPPORTED_AUDIO_MIME_PREFIXES) or mime in {
            "",
            "application/octet-stream",
        }
        ext_ok = ext in SUPPORTED_AUDIO_EXTENSIONS if ext else mime_ok

        if not ext_ok or (mime and not mime_ok):
            return SarvamSTTResult(
                ok=False,
                error_code="unsupported_format",
                error_message=(
                    f"Unsupported audio format ({ext or mime}). "
                    f"Supported: {', '.join(sorted(SUPPORTED_AUDIO_EXTENSIONS))}."
                ),
            )
        return None

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str = "audio.wav",
        content_type: Optional[str] = "audio/wav",
        language_hint: Optional[str] = None,
        mode: Optional[str] = None,
    ) -> SarvamSTTResult:
        """Transcribe audio using Sarvam AI with retries, timeout, and language detection."""
        t0 = time.perf_counter()

        validation_err = self.validate_audio_input(audio_bytes, filename, content_type)
        if validation_err is not None:
            validation_err.model = self._model
            validation_err.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            return validation_err

        if not self._api_key:
            return SarvamSTTResult(
                ok=False,
                model=self._model,
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                error_code="missing_api_key",
                error_message="SARVAM_API_KEY is not configured.",
            )

        # Map hint to Sarvam language_code & mode
        hint_lower = (language_hint or "").strip().lower()
        if hint_lower in {"hindi", "hi", "hi-in"}:
            req_lang = "hi-IN"
            req_mode = mode or "transcribe"
        elif hint_lower in {"english", "en", "en-in"}:
            req_lang = "en-IN"
            req_mode = mode or "transcribe"
        elif hint_lower in {"hinglish", "codemix", "hi-en"}:
            req_lang = "unknown"
            req_mode = mode or "codemix"
        else:
            req_lang = "unknown"
            req_mode = mode or "codemix"

        url = f"{self._base_url}/speech-to-text"
        headers = {"api-subscription-key": self._api_key}
        data = {
            "model": self._model,
            "language_code": req_lang,
            "mode": req_mode,
        }

        last_code = "api_error"
        last_msg = "Unknown Sarvam STT error."

        for attempt in range(self._max_retries + 1):
            try:
                files = {"file": (filename or "audio.wav", audio_bytes, content_type or "audio/wav")}
                if self._injected_client is not None:
                    resp = await self._injected_client.post(
                        url, headers=headers, data=data, files=files, timeout=self._timeout
                    )
                else:
                    async with httpx.AsyncClient(timeout=self._timeout) as client:
                        resp = await client.post(url, headers=headers, data=data, files=files)

                if resp.status_code == 200:
                    payload = resp.json()
                    transcript = (payload.get("transcript") or "").strip()
                    sarvam_lang = payload.get("language_code")
                    latency = round((time.perf_counter() - t0) * 1000, 2)

                    if not transcript:
                        return SarvamSTTResult(
                            ok=False,
                            sarvam_language_code=sarvam_lang,
                            model=self._model,
                            latency_ms=latency,
                            error_code="unclear_audio",
                            error_message="Speech could not be clearly recognized from the audio.",
                        )

                    resolved = detect_language(
                        transcript=transcript,
                        sarvam_language_code=sarvam_lang,
                        language_hint=language_hint,
                    )
                    return SarvamSTTResult(
                        ok=True,
                        transcript=transcript,
                        sarvam_language_code=sarvam_lang,
                        detected_language=resolved.label,
                        tts_language_code=resolved.bcp47_code,
                        language_source=resolved.source,
                        model=self._model,
                        latency_ms=latency,
                    )

                last_code = classify_http_status(resp.status_code)
                last_msg = sanitize_secret(f"HTTP {resp.status_code}: {resp.text}", self._api_key)
                if not is_retryable_status(resp.status_code):
                    break
            except Exception as exc:  # noqa: BLE001
                last_code = classify_exception(exc)
                last_msg = sanitize_secret(str(exc), self._api_key)

            if attempt < self._max_retries:
                await asyncio.sleep(0.4 * (2**attempt))

        logger.warning("Sarvam STT failed (%s): %s", last_code, last_msg)
        return SarvamSTTResult(
            ok=False,
            model=self._model,
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            error_code=last_code,
            error_message=last_msg,
        )


_stt_singleton: Optional[SarvamSTTService] = None


def get_sarvam_stt_service() -> SarvamSTTService:
    global _stt_singleton
    if _stt_singleton is None:
        _stt_singleton = SarvamSTTService()
    return _stt_singleton
