"""Reusable Twilio Programmable Voice service (SDK client, webhook validation, TwiML builders)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx

try:
    from twilio.base.exceptions import TwilioRestException
    from twilio.request_validator import RequestValidator
    from twilio.rest import Client as TwilioRestClient
    from twilio.twiml.voice_response import Connect, Gather, Hangup, Stream, VoiceResponse
except ImportError:  # pragma: no cover - handled gracefully if SDK missing
    TwilioRestException = Exception  # type: ignore[misc, assignment]
    RequestValidator = None  # type: ignore[assignment]
    TwilioRestClient = None  # type: ignore[assignment]
    Connect = Gather = Hangup = Stream = VoiceResponse = None  # type: ignore[assignment]

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class TwilioCallResult:
    ok: bool
    call_sid: Optional[str] = None
    status: str = "failed"
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class TwilioService:
    """Wrapper around Twilio Programmable Voice REST API, RequestValidator, and TwiML."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        rest_client: Optional[Any] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._account_sid = (self._settings.twilio_account_sid or "").strip()
        self._auth_token = (self._settings.twilio_auth_token or "").strip()
        self._from_number = (self._settings.twilio_phone_number or "").strip()
        self._validate_webhooks = bool(self._settings.twilio_validate_webhooks)
        self._public_base_url = self._settings.public_base_url.rstrip("/")

        if rest_client is not None:
            self._client = rest_client
        elif self._account_sid and self._auth_token and TwilioRestClient is not None:
            self._client = TwilioRestClient(self._account_sid, self._auth_token)
        else:
            self._client = None

    @property
    def is_configured(self) -> bool:
        return bool(self._account_sid and self._auth_token and self._from_number and self._client is not None)

    @property
    def from_number(self) -> str:
        return self._from_number

    @property
    def public_base_url(self) -> str:
        return self._public_base_url

    @property
    def validate_webhooks_enabled(self) -> bool:
        return self._validate_webhooks

    def build_public_url(self, path: str) -> str:
        cleaned = path if path.startswith("/") else f"/{path}"
        return f"{self._public_base_url}{cleaned}"

    def is_public_url_reachable(self) -> bool:
        lower = self._public_base_url.lower()
        return lower.startswith("https://") or (
            lower.startswith("http://") and "localhost" not in lower and "127.0.0.1" not in lower
        )

    def _sanitize_error(self, message: str) -> str:
        for secret in (self._auth_token, self._account_sid):
            if secret:
                message = message.replace(secret, "***REDACTED***")
        return message[:300]

    def validate_webhook(
        self,
        *,
        request_url: str,
        path_and_query: str,
        form_params: Dict[str, Any],
        signature: Optional[str],
    ) -> bool:
        """Validate Twilio X-Twilio-Signature when TWILIO_VALIDATE_WEBHOOKS=true."""
        if not self._validate_webhooks:
            return True
        if not self._auth_token or RequestValidator is None or not signature:
            return False

        validator = RequestValidator(self._auth_token)
        str_params = {str(k): str(v) for k, v in form_params.items()}

        if validator.validate(request_url, str_params, signature):
            return True

        # Check reconstructed public_base_url (handles ngrok / Render reverse proxies)
        proxied_url = self.build_public_url(path_and_query)
        return bool(validator.validate(proxied_url, str_params, signature))

    async def initiate_outbound_call(
        self,
        *,
        to_number: str,
        twiml_url: str,
        status_callback_url: str,
        timeout: int = 30,
    ) -> TwilioCallResult:
        """Place an outbound Programmable Voice call via Twilio REST API."""
        if not self.is_configured:
            return TwilioCallResult(
                ok=False,
                status="failed",
                error_code="missing_credentials",
                error_message="TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, or TWILIO_PHONE_NUMBER is not configured.",
            )

        def _create_call():
            return self._client.calls.create(
                to=to_number,
                from_=self._from_number,
                url=twiml_url,
                method="POST",
                status_callback=status_callback_url,
                status_callback_method="POST",
                status_callback_event=["initiated", "ringing", "answered", "completed"],
                timeout=timeout,
            )

        try:
            call = await asyncio.to_thread(_create_call)
            return TwilioCallResult(
                ok=True,
                call_sid=getattr(call, "sid", None),
                status=str(getattr(call, "status", "queued")),
            )
        except TwilioRestException as exc:
            msg = self._sanitize_error(str(exc))
            logger.warning("Twilio outbound call failed: %s", msg)
            return TwilioCallResult(
                ok=False,
                status="failed",
                error_code=f"twilio_{getattr(exc, 'code', 'rest_error')}",
                error_message=msg,
            )
        except Exception as exc:  # noqa: BLE001
            msg = self._sanitize_error(str(exc))
            logger.warning("Twilio outbound call unexpected error: %s", msg)
            return TwilioCallResult(
                ok=False,
                status="failed",
                error_code="twilio_error",
                error_message=msg,
            )

    async def fetch_recording_bytes(self, recording_url: str) -> Optional[bytes]:
        """Download a Twilio recording WAV file using Basic Auth for Sarvam STT."""
        if not recording_url:
            return None
        target_url = recording_url if recording_url.endswith(".wav") else f"{recording_url}.wav"
        auth = (self._account_sid, self._auth_token) if (self._account_sid and self._auth_token) else None
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                resp = await client.get(target_url, auth=auth)
                if resp.status_code == 200 and resp.content:
                    return resp.content
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to fetch Twilio recording: %s", self._sanitize_error(str(exc)))
        return None

    def _say_params(self, language: str) -> tuple[str, str]:
        if language.lower() in {"hindi", "hinglish"}:
            return "hi-IN", "Polly.Aditi"
        return self._settings.twilio_english_lang, self._settings.twilio_english_voice

    def build_gather_twiml(
        self,
        *,
        prompt_text: str,
        action_url: str,
        silence_url: str,
        language: str = "English",
        play_url: Optional[str] = None,
        timeout: int = 6,
    ) -> str:
        """Build interactive TwiML with barge-in speech/DTMF gather and silence redirect."""
        resp = VoiceResponse()
        say_lang, say_voice = self._say_params(language)

        gather = Gather(
            input="speech dtmf",
            action=action_url,
            method="POST",
            timeout=timeout,
            speech_timeout="auto",
            language=say_lang,
            barge_in=True,
            hints="Java, Python, SQL, placement, eligibility, Hindi, English, callback, mock interview",
        )
        if play_url:
            gather.play(play_url)
        else:
            gather.say(prompt_text, voice=say_voice, language=say_lang)

        resp.append(gather)
        resp.redirect(silence_url, method="POST")
        return str(resp)

    def build_hangup_twiml(
        self,
        *,
        message: str,
        language: str = "English",
        play_url: Optional[str] = None,
    ) -> str:
        """Build TwiML that speaks/plays a closing message and hangs up."""
        resp = VoiceResponse()
        say_lang, say_voice = self._say_params(language)
        if play_url:
            resp.play(play_url)
        else:
            resp.say(message, voice=say_voice, language=say_lang)
        resp.hangup()
        return str(resp)

    def build_media_stream_twiml(
        self,
        *,
        greeting_text: str,
        ws_stream_url: str,
        language: str = "English",
        play_url: Optional[str] = None,
    ) -> str:
        """Build TwiML connecting the call to a bidirectional Twilio Media Streams WebSocket."""
        resp = VoiceResponse()
        say_lang, say_voice = self._say_params(language)
        if play_url:
            resp.play(play_url)
        else:
            resp.say(greeting_text, voice=say_voice, language=say_lang)
        connect = Connect()
        connect.append(Stream(url=ws_stream_url))
        resp.append(connect)
        return str(resp)


_twilio_singleton: Optional[TwilioService] = None


def get_twilio_service() -> TwilioService:
    global _twilio_singleton
    if _twilio_singleton is None:
        _twilio_singleton = TwilioService()
    return _twilio_singleton
