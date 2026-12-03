"""Sarvam AI Text-to-Speech service using Bulbul v3."""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx

from app.core.config import Settings, get_settings
from app.voice.language import label_to_bcp47
from app.voice.sarvam_common import (
    classify_exception,
    classify_http_status,
    is_retryable_status,
    sanitize_secret,
)

logger = logging.getLogger(__name__)

MAX_TTS_CHARS = 2400
_AUDIO_ID_RE = re.compile(r"^[a-f0-9-]+$")


@dataclass
class SarvamTTSResult:
    ok: bool
    audio_id: Optional[str] = None
    audio_path: Optional[Path] = None
    audio_url: Optional[str] = None
    content_type: str = "audio/wav"
    language_code: str = "en-IN"
    speaker: str = ""
    model: str = ""
    latency_ms: float = 0.0
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class SarvamTTSService:
    """Reusable async client for Sarvam AI text-to-speech."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        audio_dir: Optional[Path] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._api_key = (self._settings.sarvam_api_key or "").strip()
        self._base_url = self._settings.sarvam_base_url.rstrip("/")
        self._model = self._settings.sarvam_tts_model
        self._speaker_en = self._settings.sarvam_tts_speaker_en
        self._speaker_hi = self._settings.sarvam_tts_speaker_hi
        self._timeout = float(self._settings.sarvam_timeout_seconds)
        self._max_retries = max(
            0, int(self._settings.sarvam_max_retries)
        )
        self._injected_client = http_client
        self._audio_dir = Path(
            audio_dir or self._settings.audio_cache_dir
        )
        self._audio_dir.mkdir(parents=True, exist_ok=True)

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def audio_dir(self) -> Path:
        return self._audio_dir

    def get_audio_file(self, audio_id: str) -> Optional[Path]:
        if not _AUDIO_ID_RE.match(audio_id):
            return None

        for ext in (".wav", ".mp3"):
            candidate = (self._audio_dir / f"{audio_id}{ext}").resolve()
            if (
                candidate.parent == self._audio_dir.resolve()
                and candidate.exists()
            ):
                return candidate

        return None

    def select_speaker_and_code(
        self,
        language: str,
        speaker_override: Optional[str] = None,
    ) -> tuple[str, str]:
        target_code = label_to_bcp47(language)

        if speaker_override and speaker_override.strip():
            return target_code, speaker_override.strip()

        speaker = (
            self._speaker_hi
            if target_code == "hi-IN"
            else self._speaker_en
        )

        return target_code, speaker

    @staticmethod
    def _truncate_for_tts(text: str) -> str:
        cleaned = text.strip()

        if len(cleaned) <= MAX_TTS_CHARS:
            return cleaned

        truncated = cleaned[:MAX_TTS_CHARS]

        last_stop = max(
            truncated.rfind("."),
            truncated.rfind("।"),
            truncated.rfind("!"),
            truncated.rfind("?"),
        )

        if last_stop > MAX_TTS_CHARS // 2:
            return truncated[:last_stop + 1]

        return truncated

    async def synthesize(
        self,
        *,
        text: str,
        language: str = "English",
        speaker: Optional[str] = None,
        pace: float = 0.85,
        speech_sample_rate: int = 22050,
    ) -> SarvamTTSResult:

        t0 = time.perf_counter()

        if not text or not text.strip():
            return SarvamTTSResult(
                ok=False,
                model=self._model,
                latency_ms=round(
                    (time.perf_counter() - t0) * 1000, 2
                ),
                error_code="empty_text",
                error_message="Cannot synthesize empty text.",
            )

        target_code, chosen_speaker = (
            self.select_speaker_and_code(language, speaker)
        )

        if not self._api_key:
            return SarvamTTSResult(
                ok=False,
                language_code=target_code,
                speaker=chosen_speaker,
                model=self._model,
                latency_ms=round(
                    (time.perf_counter() - t0) * 1000, 2
                ),
                error_code="missing_api_key",
                error_message="SARVAM_API_KEY is not configured.",
            )

        url = f"{self._base_url}/text-to-speech"

        headers = {
            "api-subscription-key": self._api_key,
            "Content-Type": "application/json",
        }

        payload = {
            "text": self._truncate_for_tts(text),
            "target_language_code": target_code,
            "model": self._model,
            "speaker": chosen_speaker,
            "pace": max(0.5, min(2.0, float(pace))),
            "pitch": -0.2,
            "loudness": 0.85,
            "temperature": 0.5,
            "speech_sample_rate": speech_sample_rate,
            "output_audio_codec": "wav",
        }

        last_code = "api_error"
        last_msg = "Unknown Sarvam TTS error."

        for attempt in range(self._max_retries + 1):
            try:
                if self._injected_client is not None:
                    resp = await self._injected_client.post(
                        url,
                        headers=headers,
                        json=payload,
                        timeout=self._timeout,
                    )
                else:
                    async with httpx.AsyncClient(
                        timeout=self._timeout
                    ) as client:
                        resp = await client.post(
                            url,
                            headers=headers,
                            json=payload,
                        )

                if resp.status_code == 200:
                    data = resp.json()
                    audios = data.get("audios") or []

                    if not audios or not audios[0]:
                        return SarvamTTSResult(
                            ok=False,
                            language_code=target_code,
                            speaker=chosen_speaker,
                            model=self._model,
                            error_code="empty_audio_response",
                            error_message=(
                                "Sarvam TTS returned no audio."
                            ),
                        )

                    audio_bytes = base64.b64decode(audios[0])

                    audio_id = uuid.uuid4().hex
                    out_path = self._audio_dir / f"{audio_id}.wav"
                    out_path.write_bytes(audio_bytes)

                    return SarvamTTSResult(
                        ok=True,
                        audio_id=audio_id,
                        audio_path=out_path,
                        audio_url=(
                            f"{self._settings.api_v1_prefix}"
                            f"/voice/audio/{audio_id}"
                        ),
                        content_type="audio/wav",
                        language_code=target_code,
                        speaker=chosen_speaker,
                        model=self._model,
                        latency_ms=round(
                            (time.perf_counter() - t0) * 1000, 2
                        ),
                    )

                last_code = classify_http_status(resp.status_code)

                last_msg = sanitize_secret(
                    f"HTTP {resp.status_code}: {resp.text}",
                    self._api_key,
                )

                if not is_retryable_status(resp.status_code):
                    break

            except Exception as exc:
                last_code = classify_exception(exc)
                last_msg = sanitize_secret(
                    str(exc),
                    self._api_key,
                )

            if attempt < self._max_retries:
                await asyncio.sleep(0.4 * (2 ** attempt))

        logger.warning(
            "Sarvam TTS failed (%s): %s",
            last_code,
            last_msg,
        )

        return SarvamTTSResult(
            ok=False,
            language_code=target_code,
            speaker=chosen_speaker,
            model=self._model,
            latency_ms=round(
                (time.perf_counter() - t0) * 1000, 2
            ),
            error_code=last_code,
            error_message=last_msg,
        )


_tts_singleton: Optional[SarvamTTSService] = None


def get_sarvam_tts_service() -> SarvamTTSService:
    global _tts_singleton

    if _tts_singleton is None:
        _tts_singleton = SarvamTTSService()

    return _tts_singleton