"""Voice API routes for Sarvam AI STT, TTS, audio retrieval, and bilingual pipeline."""

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.career_guidance import get_career_guidance_service
from app.core.config import get_settings
from app.database.session import get_db
from app.schemas.voice import (
    VoiceConverseResponse,
    VoiceSttResponse,
    VoiceTextConverseRequest,
    VoiceTtsRequest,
    VoiceTtsResponse,
)
from app.services.career_guidance_service import CareerGuidanceService
from app.voice.english_tts import EnglishTTSService, get_english_tts_service
from app.voice.pipeline import VoiceConversationPipeline
from app.voice.sarvam_stt import SarvamSTTService, get_sarvam_stt_service
from app.voice.sarvam_tts import SarvamTTSService, get_sarvam_tts_service

router = APIRouter(prefix="/voice", tags=["Voice (Sarvam AI)"])


def get_voice_pipeline(
    stt: SarvamSTTService = Depends(get_sarvam_stt_service),
    tts: SarvamTTSService = Depends(get_sarvam_tts_service),
    guidance: CareerGuidanceService = Depends(get_career_guidance_service),
    english_tts: EnglishTTSService = Depends(get_english_tts_service),
) -> VoiceConversationPipeline:
    return VoiceConversationPipeline(
        stt_service=stt,
        tts_service=tts,
        guidance_service=guidance,
        english_tts_service=english_tts,
    )


@router.get("/health")
async def voice_health(
    stt: SarvamSTTService = Depends(get_sarvam_stt_service),
    tts: SarvamTTSService = Depends(get_sarvam_tts_service),
    english_tts: EnglishTTSService = Depends(get_english_tts_service),
):
    settings = get_settings()
    audio_dir_writable = tts.audio_dir.exists() and tts.audio_dir.is_dir()
    configured = stt.is_configured and tts.is_configured

    return {
        "status": "ok" if configured and audio_dir_writable else "degraded",
        "sarvam_configured": configured,
        "base_url": settings.sarvam_base_url,
        "stt_model": stt.model_name,
        "tts_model": tts.model_name,
        "english_tts": {
            "provider": english_tts.provider,
            "voice": english_tts.voice_name,
            "accent": "en-US" if english_tts.provider != "sarvam" else "en-IN",
        },
        "speakers": {
            "english": english_tts.voice_name if english_tts.provider != "sarvam" else settings.sarvam_tts_speaker_en,
            "hindi": settings.sarvam_tts_speaker_hi,
        },
        "audio_cache_ready": audio_dir_writable,
        "note": "No live Sarvam API credits are consumed by this health check.",
    }


@router.post("/stt", response_model=VoiceSttResponse)
async def speech_to_text(
    file: UploadFile = File(...),
    language_hint: Optional[str] = Form(default=None, description="Optional: auto, English, Hindi, Hinglish"),
    mode: Optional[str] = Form(default=None, description="Optional Sarvam mode: transcribe, codemix, translate"),
    stt: SarvamSTTService = Depends(get_sarvam_stt_service),
):
    audio_bytes = await file.read()
    res = await stt.transcribe(
        audio_bytes=audio_bytes,
        filename=file.filename or "audio.wav",
        content_type=file.content_type,
        language_hint=language_hint,
        mode=mode,
    )
    if res.error_code in {"empty_audio", "unsupported_format", "audio_too_large"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=res.error_message)

    return VoiceSttResponse(
        ok=res.ok,
        transcript=res.transcript,
        sarvam_language_code=res.sarvam_language_code,
        detected_language=res.detected_language,
        tts_language_code=res.tts_language_code,
        language_source=res.language_source,
        model=res.model,
        latency_ms=res.latency_ms,
        error_code=res.error_code,
        error_message=res.error_message,
    )


@router.post("/tts", response_model=VoiceTtsResponse)
async def text_to_speech(
    payload: VoiceTtsRequest,
    tts: SarvamTTSService = Depends(get_sarvam_tts_service),
    english_tts: EnglishTTSService = Depends(get_english_tts_service),
):
    use_english_provider = (
        payload.language == "English"
        and english_tts.provider != "sarvam"
        and getattr(tts, "_injected_client", None) is None
    )
    if use_english_provider:
        res = await english_tts.synthesize(text=payload.text, voice_override=payload.speaker)
    else:
        res = await tts.synthesize(
            text=payload.text,
            language=payload.language,
            speaker=payload.speaker,
            pace=payload.pace,
        )
    return VoiceTtsResponse(
        ok=res.ok,
        text=payload.text,
        audio_id=res.audio_id,
        audio_url=res.audio_url,
        content_type=res.content_type if res.ok else None,
        language_code=res.language_code,
        speaker=res.speaker,
        model=res.model,
        latency_ms=res.latency_ms,
        fallback_text=payload.text if not res.ok else None,
        error_code=res.error_code,
        error_message=res.error_message,
    )


@router.post("/converse-text", response_model=VoiceConverseResponse)
async def voice_converse_text(
    payload: VoiceTextConverseRequest,
    db: Session = Depends(get_db),
    pipeline: VoiceConversationPipeline = Depends(get_voice_pipeline),
):
    return await pipeline.process_text_turn(
        db=db,
        text=payload.text,
        student_id=payload.student_id,
        session_id=payload.session_id,
        language_hint=payload.language_hint,
        include_audio=payload.include_audio,
    )


@router.post("/converse", response_model=VoiceConverseResponse)
async def voice_converse(
    file: UploadFile = File(...),
    student_id: Optional[str] = Form(default=None),
    session_id: Optional[str] = Form(default=None),
    language_hint: Optional[str] = Form(default=None),
    include_audio: bool = Query(default=True),
    db: Session = Depends(get_db),
    pipeline: VoiceConversationPipeline = Depends(get_voice_pipeline),
):
    audio_bytes = await file.read()
    # Reject invalid/empty file inputs immediately before pipeline execution
    validation_err = SarvamSTTService.validate_audio_input(
        audio_bytes, file.filename or "audio.wav", file.content_type
    )
    if validation_err is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=validation_err.error_message)

    return await pipeline.process_turn(
        db=db,
        audio_bytes=audio_bytes,
        filename=file.filename or "audio.wav",
        content_type=file.content_type,
        student_id=student_id,
        session_id=session_id,
        language_hint=language_hint,
        include_audio=include_audio,
    )


@router.get("/audio/{audio_id}")
def get_generated_audio(
    audio_id: str,
    tts: SarvamTTSService = Depends(get_sarvam_tts_service),
):
    file_path = tts.get_audio_file(audio_id)
    if not file_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audio '{audio_id}' not found.",
        )
    media_type = "audio/mpeg" if file_path.suffix.lower() == ".mp3" else "audio/wav"
    return FileResponse(path=str(file_path), media_type=media_type, filename=file_path.name)
