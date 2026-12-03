"""Bilingual Voice Conversation Pipeline (STT -> Language -> Context/DB/AI -> TTS)."""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.services.career_guidance_service import CareerGuidanceService
from app.voice.english_tts import EnglishTTSService
from app.voice.language import normalize_language_hint
from app.voice.sarvam_stt import SarvamSTTService
from app.voice.sarvam_tts import SarvamTTSService


class VoiceConversationPipeline:
    """Orchestrates Audio/Text -> Sarvam STT -> Language Detection -> CareerGuidance -> Dual-Provider TTS."""

    def __init__(
        self,
        *,
        stt_service: SarvamSTTService,
        tts_service: SarvamTTSService,
        guidance_service: CareerGuidanceService,
        english_tts_service: Optional[EnglishTTSService] = None,
    ) -> None:
        self._stt = stt_service
        self._tts = tts_service
        self._guidance = guidance_service
        self._english_tts = english_tts_service

    async def process_turn(
        self,
        *,
        db: Session,
        audio_bytes: bytes,
        filename: str,
        content_type: Optional[str],
        student_id: Optional[str] = None,
        session_id: Optional[str] = None,
        language_hint: Optional[str] = None,
        include_audio: bool = True,
    ) -> Dict[str, Any]:
        total_t0 = time.perf_counter()
        active_session_id = session_id or f"voice-{uuid.uuid4().hex[:12]}"

        # 1. Sarvam STT + Language Detection
        stt_res = await self._stt.transcribe(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
            language_hint=language_hint,
        )
        stt_ms = stt_res.latency_ms

        if not stt_res.ok:
            hinted = normalize_language_hint(language_hint) or "English"
            if stt_res.error_code == "unclear_audio":
                fallback_msg = (
                    "Maaf kijiye, aapki aawaz saaf sunai nahi di. Kripya dobara boliye."
                    if hinted in {"Hindi", "Hinglish"}
                    else "Sorry, I couldn't hear that clearly. Could you please say that again?"
                )
            else:
                fallback_msg = (
                    "Voice recognition abhi uplabdh nahi hai. Kripya thodi der baad koshish karein ya type karke poochein."
                    if hinted in {"Hindi", "Hinglish"}
                    else "Speech recognition is temporarily unavailable. Please try again shortly or type your question."
                )

            total_ms = round((time.perf_counter() - total_t0) * 1000, 2)
            return {
                "ok": False,
                "session_id": active_session_id,
                "student_id": student_id,
                "transcript": "",
                "detected_language": hinted,
                "tts_language_code": "hi-IN" if hinted in {"Hindi", "Hinglish"} else "en-US",
                "response_text": fallback_msg,
                "audio_id": None,
                "audio_url": None,
                "content_type": None,
                "stt_status": f"error:{stt_res.error_code}",
                "ai_provider_status": "skipped",
                "tts_status": "skipped",
                "eligible_placements": [],
                "retrieved_faqs": [],
                "timings_ms": {
                    "stt_ms": stt_ms,
                    "ai_ms": 0.0,
                    "tts_ms": 0.0,
                    "total_ms": total_ms,
                },
                "error_code": stt_res.error_code,
                "error_message": stt_res.error_message,
            }

        return await self._respond_and_synthesize(
            db=db,
            transcript=stt_res.transcript,
            detected_language=stt_res.detected_language,
            tts_language_code=stt_res.tts_language_code,
            stt_status=f"sarvam:{stt_res.model}",
            stt_ms=stt_ms,
            student_id=student_id,
            session_id=active_session_id,
            include_audio=include_audio,
            total_t0=total_t0,
        )

    async def process_text_turn(
        self,
        *,
        db: Session,
        text: str,
        student_id: Optional[str] = None,
        session_id: Optional[str] = None,
        language_hint: Optional[str] = None,
        include_audio: bool = True,
    ) -> Dict[str, Any]:
        """Process a typed/text conversational turn through the exact same memory, DB & TTS pipeline."""
        from app.voice.language import detect_language

        total_t0 = time.perf_counter()
        active_session_id = session_id or f"voice-{uuid.uuid4().hex[:12]}"
        resolved = detect_language(text, language_hint=language_hint)
        return await self._respond_and_synthesize(
            db=db,
            transcript=text.strip(),
            detected_language=resolved.label,
            tts_language_code="en-US" if resolved.label == "English" else resolved.bcp47_code,
            stt_status="text_input",
            stt_ms=0.0,
            student_id=student_id,
            session_id=active_session_id,
            include_audio=include_audio,
            total_t0=total_t0,
        )

    async def _respond_and_synthesize(
        self,
        *,
        db: Session,
        transcript: str,
        detected_language: str,
        tts_language_code: str,
        stt_status: str,
        stt_ms: float,
        student_id: Optional[str],
        session_id: str,
        include_audio: bool,
        total_t0: float,
    ) -> Dict[str, Any]:
        # 2. Conversational intelligence (saves ALL turns including greetings into session memory)
        ai_t0 = time.perf_counter()
        guidance_out = await self._guidance.advise(
            db=db,
            question=transcript,
            student_id=student_id,
            language=detected_language,
            session_id=session_id,
        )
        response_text = guidance_out["advice"]
        ai_ms = round((time.perf_counter() - ai_t0) * 1000, 2)

        # 3. Synthesize speech (US English neural voice for English, Sarvam AI for Hindi/Hinglish)
        audio_id: Optional[str] = None
        audio_url: Optional[str] = None
        audio_content_type: Optional[str] = None
        tts_ms = 0.0
        tts_status = "skipped"

        if include_audio:
            use_english_provider = (
                detected_language == "English"
                and self._english_tts is not None
                and self._english_tts.provider != "sarvam"
                and getattr(self._tts, "_injected_client", None) is None
            )
            if use_english_provider:
                tts_res = await self._english_tts.synthesize(text=response_text)
            else:
                tts_res = await self._tts.synthesize(
                    text=response_text,
                    language=detected_language,
                    pace=0.92,
                )
            tts_ms = tts_res.latency_ms
            if tts_res.ok:
                audio_id = tts_res.audio_id
                audio_url = tts_res.audio_url
                audio_content_type = tts_res.content_type
                tts_status = f"{tts_res.model}:{tts_res.speaker}"
            else:
                tts_status = f"fallback_text_only:{tts_res.error_code}"

        total_ms = round((time.perf_counter() - total_t0) * 1000, 2)
        return {
            "ok": True,
            "session_id": guidance_out["session_id"],
            "student_id": guidance_out["student_id"],
            "transcript": transcript,
            "detected_language": detected_language,
            "tts_language_code": "en-US" if detected_language == "English" else tts_language_code,
            "response_text": response_text,
            "audio_id": audio_id,
            "audio_url": audio_url,
            "content_type": audio_content_type,
            "stt_status": stt_status,
            "ai_provider_status": guidance_out["ai_provider_status"],
            "tts_status": tts_status,
            "eligible_placements": guidance_out["eligible_placements"],
            "retrieved_faqs": guidance_out["retrieved_faqs"],
            "timings_ms": {
                "stt_ms": stt_ms,
                "ai_ms": ai_ms,
                "tts_ms": tts_ms,
                "total_ms": total_ms,
            },
            "error_code": None,
            "error_message": None,
        }
