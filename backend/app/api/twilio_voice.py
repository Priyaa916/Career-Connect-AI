"""Twilio Programmable Voice endpoints: inbound/outbound webhooks, outbound call API, status & Media Streams."""

from __future__ import annotations

import base64
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.api.career_guidance import get_career_guidance_service
from app.api.mock_interviews import get_mock_interview_service
from app.database.session import SessionLocal, get_db
from app.models.call_log import CallLog
from app.schemas.twilio import CallLogOut, OutboundCallRequest, OutboundCallResponse
from app.services.call_session_service import CallSessionService
from app.services.career_guidance_service import CareerGuidanceService
from app.services.memory_service import ConversationMemoryManager, get_memory_manager
from app.services.mock_interview_service import MockInterviewService
from app.services.twilio_service import TwilioService, get_twilio_service
from app.voice.audio_codec import mulaw_to_wav_bytes, wav_bytes_to_mulaw
from app.voice.sarvam_stt import SarvamSTTService, get_sarvam_stt_service
from app.voice.sarvam_tts import SarvamTTSService, get_sarvam_tts_service

router = APIRouter(prefix="/twilio", tags=["Twilio Voice"])


def get_call_session_service(
    twilio_service: TwilioService = Depends(get_twilio_service),
    stt_service: SarvamSTTService = Depends(get_sarvam_stt_service),
    tts_service: SarvamTTSService = Depends(get_sarvam_tts_service),
    guidance_service: CareerGuidanceService = Depends(get_career_guidance_service),
    mock_interview_service: MockInterviewService = Depends(get_mock_interview_service),
    memory: ConversationMemoryManager = Depends(get_memory_manager),
) -> CallSessionService:
    return CallSessionService(
        twilio_service=twilio_service,
        stt_service=stt_service,
        tts_service=tts_service,
        guidance_service=guidance_service,
        mock_interview_service=mock_interview_service,
        memory=memory,
    )


async def _parse_and_validate_twilio_form(
    request: Request,
    twilio_service: TwilioService,
) -> Dict[str, str]:
    form = await request.form()
    params = {str(k): str(v) for k, v in form.items()}
    signature = request.headers.get("X-Twilio-Signature")
    path_and_query = request.url.path + (f"?{request.url.query}" if request.url.query else "")

    valid = twilio_service.validate_webhook(
        request_url=str(request.url),
        path_and_query=path_and_query,
        form_params=params,
        signature=signature,
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Twilio webhook signature.",
        )
    return params


@router.get("/health")
def twilio_health(
    twilio_service: TwilioService = Depends(get_twilio_service),
    stt: SarvamSTTService = Depends(get_sarvam_stt_service),
    tts: SarvamTTSService = Depends(get_sarvam_tts_service),
):
    return {
        "status": "ok" if twilio_service.is_configured else "degraded",
        "twilio_configured": twilio_service.is_configured,
        "from_number_configured": bool(twilio_service.from_number),
        "webhook_validation_enabled": twilio_service.validate_webhooks_enabled,
        "public_base_url": twilio_service.public_base_url,
        "public_url_reachable_by_twilio": twilio_service.is_public_url_reachable(),
        "sarvam_stt_configured": stt.is_configured,
        "sarvam_tts_configured": tts.is_configured,
        "note": "Set PUBLIC_BASE_URL to your ngrok or Render HTTPS URL for live Twilio calls.",
    }


@router.post("/outbound/call", response_model=OutboundCallResponse)
async def trigger_outbound_call(
    payload: OutboundCallRequest,
    db: Session = Depends(get_db),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    return await call_service.initiate_outbound_call(
        db=db,
        student_id=payload.student_id,
        drive_code=payload.drive_code,
        purpose=payload.purpose,
        custom_message=payload.custom_message,
    )


@router.post("/outbound/twiml/{call_id}")
async def outbound_call_twiml(
    call_id: str,
    request: Request,
    db: Session = Depends(get_db),
    twilio_service: TwilioService = Depends(get_twilio_service),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    params = await _parse_and_validate_twilio_form(request, twilio_service)
    twiml = await call_service.build_outbound_twiml(
        db=db,
        call_id=call_id,
        call_sid=params.get("CallSid"),
    )
    return Response(content=twiml, media_type="application/xml")


@router.post("/inbound")
async def inbound_call_webhook(
    request: Request,
    db: Session = Depends(get_db),
    twilio_service: TwilioService = Depends(get_twilio_service),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    params = await _parse_and_validate_twilio_form(request, twilio_service)
    twiml = await call_service.handle_inbound_call(
        db=db,
        call_sid=params.get("CallSid", ""),
        from_number=params.get("From", ""),
        to_number=params.get("To"),
    )
    return Response(content=twiml, media_type="application/xml")


@router.post("/turn/{call_id}")
async def handle_call_turn(
    call_id: str,
    request: Request,
    db: Session = Depends(get_db),
    twilio_service: TwilioService = Depends(get_twilio_service),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    params = await _parse_and_validate_twilio_form(request, twilio_service)
    twiml = await call_service.handle_caller_turn(
        db=db,
        call_id=call_id,
        speech_result=params.get("SpeechResult"),
        digits=params.get("Digits"),
        recording_url=params.get("RecordingUrl"),
    )
    return Response(content=twiml, media_type="application/xml")


@router.post("/silence/{call_id}")
async def handle_call_silence(
    call_id: str,
    request: Request,
    db: Session = Depends(get_db),
    twilio_service: TwilioService = Depends(get_twilio_service),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    await _parse_and_validate_twilio_form(request, twilio_service)
    twiml = await call_service.handle_silence(db=db, call_id=call_id)
    return Response(content=twiml, media_type="application/xml")


@router.post("/status")
async def twilio_status_callback(
    request: Request,
    db: Session = Depends(get_db),
    twilio_service: TwilioService = Depends(get_twilio_service),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    params = await _parse_and_validate_twilio_form(request, twilio_service)
    call_sid = params.get("CallSid", "")
    call_status = params.get("CallStatus", "unknown")
    duration_raw = params.get("CallDuration")
    duration = int(duration_raw) if duration_raw and duration_raw.isdigit() else None

    updated = call_service.handle_status_callback(
        db=db,
        call_sid=call_sid,
        call_status=call_status,
        call_duration=duration,
        error_code=params.get("ErrorCode"),
        error_message=params.get("ErrorMessage"),
    )
    return {
        "received": True,
        "call_sid": call_sid,
        "status": call_status,
        "matched_call_id": updated.call_id if updated else None,
    }


@router.get("/calls", response_model=List[CallLogOut])
def list_calls(
    call_type: Optional[str] = Query(default=None),
    student_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(CallLog)
    if call_type:
        query = query.filter(CallLog.call_type == call_type)
    if student_id:
        query = query.filter(CallLog.student_id == student_id)
    return query.order_by(CallLog.started_at.desc()).limit(limit).all()


@router.get("/calls/{call_id}", response_model=CallLogOut)
def get_call(call_id: str, db: Session = Depends(get_db)):
    call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
    if not call_log:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Call '{call_id}' not found.")
    return call_log


@router.websocket("/media-stream/{call_id}")
async def twilio_media_stream(websocket: WebSocket, call_id: str):
    """Bidirectional Twilio Media Streams WebSocket (8kHz mu-law -> Sarvam STT -> Gemini -> Sarvam TTS)."""
    await websocket.accept()
    stream_sid: Optional[str] = None
    mulaw_buffer = bytearray()

    stt_service = get_sarvam_stt_service()
    tts_service = get_sarvam_tts_service()
    from app.services.faq_service import get_faq_service
    from app.services.gemini_service import get_gemini_service

    guidance = CareerGuidanceService(
        gemini=get_gemini_service(),
        faq_service=get_faq_service(),
        memory=get_memory_manager(),
    )

    try:
        while True:
            raw_msg = await websocket.receive_text()
            event = json.loads(raw_msg)
            event_type = event.get("event")

            if event_type == "start":
                stream_sid = (event.get("start") or {}).get("streamSid")
            elif event_type == "media":
                payload_b64 = (event.get("media") or {}).get("payload")
                if payload_b64:
                    mulaw_buffer.extend(base64.b64decode(payload_b64))
                    # Process once ~2.5 seconds of 8kHz audio (20,000 bytes) accumulates, or on explicit flush
                    if len(mulaw_buffer) >= 20000:
                        await _process_stream_utterance(
                            websocket=websocket,
                            stream_sid=stream_sid,
                            call_id=call_id,
                            mulaw_bytes=bytes(mulaw_buffer),
                            stt_service=stt_service,
                            tts_service=tts_service,
                            guidance=guidance,
                        )
                        mulaw_buffer.clear()
            elif event_type == "flush" and mulaw_buffer:
                await _process_stream_utterance(
                    websocket=websocket,
                    stream_sid=stream_sid,
                    call_id=call_id,
                    mulaw_bytes=bytes(mulaw_buffer),
                    stt_service=stt_service,
                    tts_service=tts_service,
                    guidance=guidance,
                )
                mulaw_buffer.clear()
            elif event_type == "stop":
                if mulaw_buffer:
                    await _process_stream_utterance(
                        websocket=websocket,
                        stream_sid=stream_sid,
                        call_id=call_id,
                        mulaw_bytes=bytes(mulaw_buffer),
                        stt_service=stt_service,
                        tts_service=tts_service,
                        guidance=guidance,
                    )
                    mulaw_buffer.clear()
                break
    except WebSocketDisconnect:
        pass


async def _process_stream_utterance(
    *,
    websocket: WebSocket,
    stream_sid: Optional[str],
    call_id: str,
    mulaw_bytes: bytes,
    stt_service: SarvamSTTService,
    tts_service: SarvamTTSService,
    guidance: CareerGuidanceService,
) -> None:
    wav_in = mulaw_to_wav_bytes(mulaw_bytes, sample_rate=8000)
    stt_res = await stt_service.transcribe(audio_bytes=wav_in, filename="stream.wav", content_type="audio/wav")
    if not stt_res.ok:
        return

    with SessionLocal() as db:
        call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
        verified_sid = call_log.student_id if (call_log and call_log.caller_verified) else None
        out = await guidance.advise(
            db=db,
            question=stt_res.transcript,
            student_id=verified_sid,
            language=stt_res.detected_language,
            session_id=call_id,
        )

    tts_res = await tts_service.synthesize(
        text=out["advice"],
        language=stt_res.detected_language,
        speech_sample_rate=8000,
    )
    if tts_res.ok and tts_res.audio_path and tts_res.audio_path.exists() and stream_sid:
        mulaw_out = wav_bytes_to_mulaw(tts_res.audio_path.read_bytes(), target_rate=8000)
        if mulaw_out:
            await websocket.send_text(
                json.dumps(
                    {
                        "event": "media",
                        "streamSid": stream_sid,
                        "media": {"payload": base64.b64encode(mulaw_out).decode("ascii")},
                    }
                )
            )
