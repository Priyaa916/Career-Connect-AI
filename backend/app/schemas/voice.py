"""Pydantic schemas for Voice (Sarvam STT, TTS, and bilingual conversation pipeline)."""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

AllowedVoiceLanguage = Literal["English", "Hindi", "Hinglish"]


class VoiceSttResponse(BaseModel):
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


class VoiceTtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2500)
    language: AllowedVoiceLanguage = Field(default="English")
    speaker: Optional[str] = None
    pace: float = Field(default=1.0, ge=0.5, le=2.0)


class VoiceTextConverseRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    student_id: Optional[str] = None
    session_id: Optional[str] = None
    language_hint: Optional[str] = None
    include_audio: bool = True


class VoiceTtsResponse(BaseModel):
    ok: bool
    text: str
    audio_id: Optional[str] = None
    audio_url: Optional[str] = None
    content_type: Optional[str] = None
    language_code: str = "en-IN"
    speaker: str = ""
    model: str = ""
    latency_ms: float = 0.0
    fallback_text: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class VoiceTimings(BaseModel):
    stt_ms: float
    ai_ms: float
    tts_ms: float
    total_ms: float


class VoiceConverseResponse(BaseModel):
    ok: bool
    session_id: str
    student_id: Optional[str] = None
    transcript: str
    detected_language: str
    tts_language_code: str
    response_text: str
    audio_id: Optional[str] = None
    audio_url: Optional[str] = None
    content_type: Optional[str] = None
    stt_status: str
    ai_provider_status: str
    tts_status: str
    eligible_placements: List[Dict[str, Any]] = Field(default_factory=list)
    retrieved_faqs: List[Dict[str, Any]] = Field(default_factory=list)
    timings_ms: VoiceTimings
    error_code: Optional[str] = None
    error_message: Optional[str] = None
