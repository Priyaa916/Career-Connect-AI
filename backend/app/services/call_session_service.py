"""Call Session Orchestrator integrating Twilio Voice with Sarvam STT/TTS, Gemini, and SQLite."""

from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.resilience import get_fallback_message, is_retryable_call_error
from app.models.call_log import CallLog
from app.models.campaign import CampaignRecipient, OutboundCampaign
from app.models.placement import Placement
from app.models.student import Student
from app.services.career_guidance_service import CareerGuidanceService
from app.services.eligibility_service import evaluate_eligibility
from app.services.memory_service import ConversationMemoryManager
from app.services.mock_interview_service import MockInterviewService
from app.services.twilio_service import TwilioService
from app.voice.language import detect_language
from app.voice.sarvam_stt import SarvamSTTService
from app.voice.sarvam_tts import SarvamTTSService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_phone(phone: Optional[str]) -> str:
    if not phone:
        return ""
    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    if cleaned and not cleaned.startswith("+") and cleaned.isdigit():
        cleaned = f"+{cleaned}"
    return cleaned


class CallSessionService:
    """Manages inbound and outbound voice call flows, verification, and TwiML responses."""

    def __init__(
        self,
        *,
        twilio_service: TwilioService,
        stt_service: SarvamSTTService,
        tts_service: SarvamTTSService,
        guidance_service: CareerGuidanceService,
        mock_interview_service: MockInterviewService,
        memory: ConversationMemoryManager,
    ) -> None:
        self._twilio = twilio_service
        self._stt = stt_service
        self._tts = tts_service
        self._guidance = guidance_service
        self._mock_interview = mock_interview_service
        self._memory = memory
        self._settings = getattr(twilio_service, "_settings", None) or get_settings()

    def _find_student_by_phone(self, db: Session, phone: str) -> Optional[Student]:
        norm = normalize_phone(phone)
        if not norm:
            return None
        student = db.query(Student).filter(Student.phone_number == norm).first()
        if student:
            return student
        # Match last 10 digits if country code formatting differs
        digits = re.sub(r"\D", "", norm)[-10:]
        if len(digits) == 10:
            for cand in db.query(Student).all():
                if re.sub(r"\D", "", cand.phone_number)[-10:] == digits:
                    return cand
        return None

    async def _synthesize_play_url(self, text: str, language: str) -> Optional[str]:
        url, _ = await self._synthesize_with_timing(text, language)
        return url

    async def _synthesize_with_timing(self, text: str, language: str) -> Tuple[Optional[str], float]:
        """Attempt Sarvam TTS synthesis for Hindi/Hinglish (and English if enabled).

        For English phone calls, defaults to Twilio's gentle female American English neural voice
        unless USE_SARVAM_TTS_FOR_ENGLISH_CALLS=true is configured.
        """
        is_english = language.lower() == "english"
        if is_english and not self._settings.use_sarvam_tts_for_english_calls:
            return None, 0.0
        if not self._tts.is_configured:
            return None, 0.0
        tts_res = await self._tts.synthesize(text=text, language=language)
        if not tts_res.ok or not tts_res.audio_url:
            return None, tts_res.latency_ms
        return self._twilio.build_public_url(tts_res.audio_url), tts_res.latency_ms

    def _append_call_transcript(
        self,
        call_log: CallLog,
        speaker: str,
        text: str,
        language: str,
    ) -> None:
        turns = list(call_log.transcript or [])
        turns.append(
            {
                "speaker": speaker,
                "text": text,
                "language": language,
                "timestamp": _utcnow().isoformat(),
            }
        )
        call_log.transcript = turns

    def _turn_action_url(self, call_id: str) -> str:
        prefix = self._settings.api_v1_prefix
        return self._twilio.build_public_url(f"{prefix}/twilio/turn/{call_id}")

    def _silence_action_url(self, call_id: str) -> str:
        prefix = self._settings.api_v1_prefix
        return self._twilio.build_public_url(f"{prefix}/twilio/silence/{call_id}")

    # ------------------------------------------------------------------
    # Outbound Calling
    # ------------------------------------------------------------------
    async def initiate_outbound_call(
        self,
        *,
        db: Session,
        student_id: str,
        drive_code: Optional[str] = None,
        purpose: str = "placement_notification",
        custom_message: Optional[str] = None,
        campaign_id: Optional[str] = None,
        campaign_item_id: Optional[int] = None,
        retry_count: int = 0,
    ) -> Dict[str, Any]:
        student = db.query(Student).filter(Student.student_id == student_id).first()
        if not student:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Student '{student_id}' not found.",
            )
        if not student.call_consent:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Student '{student_id}' has opted out of automated calls (call_consent=false).",
            )

        placement: Optional[Placement] = None
        if drive_code:
            placement = db.query(Placement).filter(Placement.drive_code == drive_code).first()
            if not placement:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Placement drive '{drive_code}' not found.",
                )

        call_id = f"call-{uuid.uuid4().hex[:12]}"
        prefix = self._settings.api_v1_prefix
        twiml_url = self._twilio.build_public_url(f"{prefix}/twilio/outbound/twiml/{call_id}")
        status_url = self._twilio.build_public_url(f"{prefix}/twilio/status")

        call_log = CallLog(
            call_id=call_id,
            student_id=student.student_id,
            drive_code=placement.drive_code if placement else None,
            campaign_id=campaign_id,
            campaign_item_id=campaign_item_id,
            call_type="outbound",
            purpose=purpose,
            phone_number=student.phone_number,
            caller_verified=True,  # Outbound call targets registered consented student directly
            language_used=student.preferred_language,
            status="initiating",
            outcome="pending",
            retry_count=retry_count,
            stage_timestamps={"created_at": _utcnow().isoformat()},
            transcript=[],
        )
        db.add(call_log)
        db.commit()
        db.refresh(call_log)

        self._memory.get_or_create(
            session_id=call_id,
            session_type="voice_call",
            student_id=student.student_id,
            student_context={
                "branch": student.branch,
                "cgpa": student.cgpa,
                "skills": student.technical_skills,
                "preferred_role": student.preferred_job_role,
                "language": student.preferred_language,
            },
            metadata={
                "call_type": "outbound",
                "drive_code": placement.drive_code if placement else None,
                "purpose": purpose,
                "custom_message": custom_message,
            },
        )

        twilio_res = await self._twilio.initiate_outbound_call(
            to_number=student.phone_number,
            twiml_url=twiml_url,
            status_callback_url=status_url,
        )

        if twilio_res.ok:
            call_log.twilio_call_sid = twilio_res.call_sid
            call_log.status = twilio_res.status
            call_log.outcome = "dialing"
            stamps = dict(call_log.stage_timestamps or {})
            stamps["twilio_queued_at"] = _utcnow().isoformat()
            call_log.stage_timestamps = stamps
        else:
            call_log.status = "failed"
            call_log.outcome = f"failed:{twilio_res.error_code}"
            call_log.error_details = twilio_res.error_message
            call_log.ended_at = _utcnow()
            self._memory.clear_session(call_id)

        db.commit()
        db.refresh(call_log)

        return {
            "ok": twilio_res.ok,
            "call_id": call_log.call_id,
            "twilio_call_sid": call_log.twilio_call_sid,
            "student_id": student.student_id,
            "drive_code": call_log.drive_code,
            "phone_number": student.phone_number,
            "status": call_log.status,
            "twiml_url": twiml_url,
            "error_code": twilio_res.error_code,
            "error_message": twilio_res.error_message,
        }

    async def build_outbound_twiml(
        self,
        *,
        db: Session,
        call_id: str,
        call_sid: Optional[str] = None,
    ) -> str:
        call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
        if not call_log:
            return self._twilio.build_hangup_twiml(
                message="Sorry, we could not locate this placement call session. Goodbye."
            )

        if call_sid and not call_log.twilio_call_sid:
            call_log.twilio_call_sid = call_sid
        call_log.status = "in-progress"
        stamps = dict(call_log.stage_timestamps or {})
        stamps["answered_at"] = _utcnow().isoformat()
        call_log.stage_timestamps = stamps

        student = db.query(Student).filter(Student.student_id == call_log.student_id).first()
        placement = (
            db.query(Placement).filter(Placement.drive_code == call_log.drive_code).first()
            if call_log.drive_code
            else None
        )

        # Pick first eligible open drive if none explicitly specified
        if placement is None and student is not None:
            for cand in db.query(Placement).filter(Placement.status != "Closed").order_by(Placement.application_deadline.asc()).all():
                elig, _, _, _ = evaluate_eligibility(student, cand)
                if elig:
                    placement = cand
                    call_log.drive_code = cand.drive_code
                    break

        mem = self._memory.get(call_id)
        custom_msg = mem.metadata.get("custom_message") if mem else None
        lang = call_log.language_used or (student.preferred_language if student else "English")
        name = student.full_name if student else "Student"

        greeting = self._build_outbound_greeting(
            name=name,
            language=lang,
            purpose=call_log.purpose,
            placement=placement,
            custom_message=custom_msg,
        )

        self._append_call_transcript(call_log, "assistant", greeting, lang)
        self._memory.get_or_create(
            session_id=call_id,
            session_type="voice_call",
            student_id=call_log.student_id,
        )
        self._memory.append_turn(call_id, "assistant", greeting)
        db.commit()

        play_url = await self._synthesize_play_url(greeting, lang)
        return self._twilio.build_gather_twiml(
            prompt_text=greeting,
            action_url=self._turn_action_url(call_id),
            silence_url=self._silence_action_url(call_id),
            language=lang,
            play_url=play_url,
        )

    @staticmethod
    def _build_outbound_greeting(
        *,
        name: str,
        language: str,
        purpose: str,
        placement: Optional[Placement],
        custom_message: Optional[str],
    ) -> str:
        is_hindi = language.lower() in {"hindi", "hinglish"}
        if custom_message:
            suffix = " Kya aap is drive ya preparation ke baare mein koi sawal poochna chahenge?" if is_hindi else " Would you like to ask any questions about this drive or interview preparation?"
            return f"{custom_message.strip()} {suffix}"

        if placement:
            if is_hindi:
                date_note = (
                    f"Assessment date {placement.assessment_date.isoformat()} hai."
                    if placement.assessment_date
                    else f"Application deadline {placement.application_deadline.isoformat()} hai."
                )
                return (
                    f"Namaste {name}, main CareerConnect AI bol rahi hoon. "
                    f"Aapke liye {placement.company_name} mein {placement.job_role} ({placement.salary_package}) ki placement update hai. "
                    f"{date_note} Kya aap eligibility, interview process, ya preparation ke baare mein kuch poochna chahenge?"
                )
            date_note = (
                f"The assessment date is {placement.assessment_date.isoformat()}."
                if placement.assessment_date
                else f"The application deadline is {placement.application_deadline.isoformat()}."
            )
            return (
                f"Hello {name}, this is CareerConnect AI calling with a placement update. "
                f"{placement.company_name} is hiring for {placement.job_role} at {placement.salary_package}, and your profile matches. "
                f"{date_note} You can ask me about eligibility, selection rounds, or interview preparation now."
            )

        if is_hindi:
            return (
                f"Namaste {name}, main CareerConnect AI se baat kar rahi hoon. "
                "Aap apni placement eligibility, resume, ya mock interview ke baare mein mujhse sawal pooch sakte hain."
            )
        return (
            f"Hello {name}, this is CareerConnect AI calling to check in on your placement preparation. "
            "Feel free to ask about upcoming drives, career guidance, or practise a quick mock interview question."
        )

    # ------------------------------------------------------------------
    # Inbound Calling
    # ------------------------------------------------------------------
    async def handle_inbound_call(
        self,
        *,
        db: Session,
        call_sid: str,
        from_number: str,
        to_number: Optional[str] = None,
    ) -> str:
        norm_from = normalize_phone(from_number)
        student = self._find_student_by_phone(db, norm_from)
        call_id = f"call-{uuid.uuid4().hex[:12]}"
        lang = student.preferred_language if student else "English"

        call_log = CallLog(
            call_id=call_id,
            twilio_call_sid=call_sid or None,
            student_id=student.student_id if student else None,
            call_type="inbound",
            purpose="inbound_support",
            phone_number=norm_from or "unknown",
            caller_verified=False,
            language_used=lang,
            status="in-progress",
            outcome="active",
            stage_timestamps={"inbound_received_at": _utcnow().isoformat()},
            transcript=[],
        )
        db.add(call_log)
        db.commit()
        db.refresh(call_log)

        self._memory.get_or_create(
            session_id=call_id,
            session_type="voice_call",
            student_id=student.student_id if student else None,
            metadata={"call_type": "inbound", "verified": False},
        )

        if student:
            if lang.lower() in {"hindi", "hinglish"}:
                greeting = (
                    "Namaste! CareerConnect AI mein aapka swagat hai. "
                    "Aapki personal placement details check karne ke liye kripya apna Student ID ya branch aur graduation year batayein, "
                    "ya general career guidance ke liye seedha apna sawal poochein."
                )
            else:
                greeting = (
                    "Welcome to CareerConnect AI, your bilingual placement assistant. "
                    "Your phone number is registered with us. To access personal placement details, please state your Student ID or branch and graduation year, "
                    "or simply ask any general career question."
                )
        else:
            greeting = (
                "Welcome to CareerConnect AI. I can help you with general career roadmaps, technical interview prep, or campus FAQs in English, Hindi, or Hinglish. "
                "If you are a registered student and want personalized drive details, please state your Student ID and branch, or ask a general career question now."
            )

        self._append_call_transcript(call_log, "assistant", greeting, lang)
        self._memory.append_turn(call_id, "assistant", greeting)
        db.commit()

        play_url = await self._synthesize_play_url(greeting, lang)
        return self._twilio.build_gather_twiml(
            prompt_text=greeting,
            action_url=self._turn_action_url(call_id),
            silence_url=self._silence_action_url(call_id),
            language=lang,
            play_url=play_url,
        )

    # ------------------------------------------------------------------
    # Real-Time Voice Turn Handling (Inbound + Outbound Q&A)
    # ------------------------------------------------------------------
    async def handle_caller_turn(
        self,
        *,
        db: Session,
        call_id: str,
        speech_result: Optional[str] = None,
        digits: Optional[str] = None,
        recording_url: Optional[str] = None,
    ) -> str:
        t0 = time.perf_counter()
        call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
        if not call_log:
            return self._twilio.build_hangup_twiml(
                message="This call session is no longer active. Please call back anytime. Goodbye."
            )

        utterance = (speech_result or "").strip()
        stt_ms = 0.0

        # If Twilio provided a RecordingUrl without SpeechResult, transcribe with Sarvam STT
        if not utterance and recording_url:
            audio_bytes = await self._twilio.fetch_recording_bytes(recording_url)
            if audio_bytes:
                stt_res = await self._stt.transcribe(
                    audio_bytes=audio_bytes,
                    filename="twilio_turn.wav",
                    content_type="audio/wav",
                )
                stt_ms = stt_res.latency_ms
                if stt_res.ok:
                    utterance = stt_res.transcript

        # Handle DTMF shortcuts
        if not utterance and digits:
            d = digits.strip()
            if d == "9":
                utterance = "Please arrange a callback"
            elif d == "1":
                call_log.language_used = "English"
                utterance = "Continue in English"
            elif d == "2":
                call_log.language_used = "Hindi"
                utterance = "Hindi mein baat kijiye"
            elif d == "0":
                utterance = "General career guidance"
            else:
                utterance = f"Student verification code {d}"

        if not utterance:
            return await self.handle_silence(db=db, call_id=call_id)

        # Detect language on the spoken turn
        resolved_lang = detect_language(utterance)
        if resolved_lang.source != "default":
            call_log.language_used = resolved_lang.label
        active_lang = call_log.language_used or "English"
        is_hindi = active_lang.lower() in {"hindi", "hinglish"}

        self._append_call_transcript(call_log, "caller", utterance, active_lang)
        self._memory.get_or_create(
            session_id=call_id,
            session_type="voice_call",
            student_id=call_log.student_id,
        )
        self._memory.append_turn(call_id, "user", utterance)

        lower = utterance.lower()

        # 1. Hangup / Goodbye intent
        if any(w in lower for w in ["bye", "goodbye", "thank you bye", "hang up", "dhanyawad bye", "bas itna hi"]):
            closing = (
                "CareerConnect AI ko call karne ke liye dhanyawad! Aapke placements ke liye shubhkamnayein. Namaste!"
                if is_hindi
                else "Thank you for calling CareerConnect AI. Wishing you the very best for your placements. Goodbye!"
            )
            call_log.outcome = "completed"
            self._append_call_transcript(call_log, "assistant", closing, active_lang)
            db.commit()
            self._memory.clear_session(call_id)
            play_url = await self._synthesize_play_url(closing, active_lang)
            return self._twilio.build_hangup_twiml(message=closing, language=active_lang, play_url=play_url)

        # 2. Callback request intent
        if any(w in lower for w in ["callback", "call back", "call me later", "human", "coordinator", "baad mein call"]):
            call_log.callback_requested = True
            call_log.outcome = "callback_requested"
            reply = (
                "Bilkul, maine aapki callback request darj kar li hai. Hamare placement coordinator aapse jald sampark karenge. Dhanyawad!"
                if is_hindi
                else "Sure, I have logged your callback request. A placement coordinator will reach out to you shortly. Thank you!"
            )
            self._append_call_transcript(call_log, "assistant", reply, active_lang)
            db.commit()
            self._memory.clear_session(call_id)
            play_url = await self._synthesize_play_url(reply, active_lang)
            return self._twilio.build_hangup_twiml(message=reply, language=active_lang, play_url=play_url)

        # 3. Identity verification check before disclosing private student records
        just_verified = False
        if not call_log.caller_verified:
            just_verified = self._try_verify_caller(db=db, call_log=call_log, utterance=utterance)

        if just_verified and len(utterance.split()) <= 6:
            student = db.query(Student).filter(Student.student_id == call_log.student_id).first()
            name = student.full_name if student else "Student"
            reply = (
                f"Dhanyawad {name}, aapki identity verify ho gayi hai. Ab aap apni eligible placement drives, dates, ya interview prep ke baare mein pooch sakte hain."
                if is_hindi
                else f"Thank you {name}, your identity is now verified. You can ask about your eligible placement drives, upcoming deadlines, or start a mock interview."
            )
            self._append_call_transcript(call_log, "assistant", reply, active_lang)
            self._memory.append_turn(call_id, "assistant", reply)
            db.commit()
            play_url = await self._synthesize_play_url(reply, active_lang)
            return self._twilio.build_gather_twiml(
                prompt_text=reply,
                action_url=self._turn_action_url(call_id),
                silence_url=self._silence_action_url(call_id),
                language=active_lang,
                play_url=play_url,
            )

        gemini_t0 = time.perf_counter()
        try:
            # 4. Voice Mock Interview routing (if active or explicitly requested)
            mem = self._memory.get(call_id)
            active_mi_id = mem.metadata.get("mock_interview_session_id") if mem else None

            if active_mi_id:
                if any(w in lower for w in ["stop interview", "end interview", "finish interview", "band karo"]):
                    ended = await self._mock_interview.end_session(db=db, session_id=active_mi_id)
                    if mem:
                        mem.metadata.pop("mock_interview_session_id", None)
                    reply = (
                        f"Mock interview complete! Overall score: {ended.overall_score}/10. {ended.final_summary} "
                        "Would you like to ask any other career or placement question?"
                    )
                else:
                    ans_out = await self._mock_interview.submit_answer(
                        db=db, session_id=active_mi_id, answer=utterance
                    )
                    turn = ans_out["evaluated_turn"]
                    if ans_out["ready_to_finish"]:
                        ended = await self._mock_interview.end_session(db=db, session_id=active_mi_id)
                        if mem:
                            mem.metadata.pop("mock_interview_session_id", None)
                        reply = (
                            f"{turn['feedback']} Final interview score: {ended.overall_score}/10. "
                            f"{ended.final_summary} What else can I help you with?"
                        )
                    else:
                        reply = (
                            f"Score {turn['technical_knowledge_score']}/10. {turn['feedback']} "
                            f"Next question: {ans_out['next_question']}"
                        )
            elif any(w in lower for w in ["mock interview", "practice interview", "technical question", "interview practice"]):
                student = (
                    db.query(Student).filter(Student.student_id == call_log.student_id).first()
                    if call_log.caller_verified and call_log.student_id
                    else None
                )
                role = student.preferred_job_role if student else "Software Engineer"
                for r_kw, r_name in [
                    ("java", "Java Developer"),
                    ("python", "Python Developer"),
                    ("full stack", "Full-Stack Developer"),
                    ("ai", "AI/ML Engineer"),
                    ("data", "Data Analyst"),
                ]:
                    if r_kw in lower:
                        role = r_name
                        break
                mi_session = await self._mock_interview.start_session(
                    db=db,
                    job_role=role,
                    student_id=student.student_id if student else None,
                    language=active_lang,
                    max_questions=3,
                )
                if mem:
                    mem.metadata["mock_interview_session_id"] = mi_session.session_id
                reply = f"Starting a {role} mock interview. Question 1: {mi_session.current_question}"
            else:
                # 5. Career Guidance + DB Placement Retrieval + FAQ Retrieval
                # Only pass student_id when caller_verified is True!
                verified_student_id = call_log.student_id if call_log.caller_verified else None
                guidance_out = await self._guidance.advise(
                    db=db,
                    question=utterance,
                    student_id=verified_student_id,
                    language=active_lang,
                    session_id=call_id,
                )
                reply = guidance_out["advice"]

                # If caller asks about personal records while unverified, gently note verification
                if (
                    not call_log.caller_verified
                    and any(w in lower for w in ["my cgpa", "my eligibility", "my profile", "am i eligible", "meri eligibility"])
                ):
                    note = (
                        " (Personal records ke liye apna Student ID aur branch verify karein.)"
                        if is_hindi
                        else " (To check your personal academic record, please state your Student ID or branch and graduation year.)"
                    )
                    reply = f"{reply}{note}"
        except Exception as exc:  # noqa: BLE001
            call_log.error_details = f"turn_fallback: {str(exc)[:200]}"
            reply = get_fallback_message("gemini_unavailable", active_lang)

        gemini_ms = round((time.perf_counter() - gemini_t0) * 1000, 2)
        play_url, tts_ms = await self._synthesize_with_timing(reply, active_lang)
        total_ms = round((time.perf_counter() - t0) * 1000, 2)

        call_log.stt_latency_ms = stt_ms or call_log.stt_latency_ms
        call_log.gemini_latency_ms = gemini_ms
        call_log.tts_latency_ms = tts_ms or call_log.tts_latency_ms
        call_log.ai_latency_ms = gemini_ms
        call_log.total_processing_ms = total_ms
        call_log.silence_count = 0
        if stt_ms or tts_ms:
            stamps = dict(call_log.stage_timestamps or {})
            if stt_ms:
                stamps["last_stt_ms"] = stt_ms
            if tts_ms:
                stamps["last_tts_ms"] = tts_ms
            stamps["last_gemini_ms"] = gemini_ms
            call_log.stage_timestamps = stamps

        self._append_call_transcript(call_log, "assistant", reply, active_lang)
        self._memory.append_turn(call_id, "assistant", reply)
        db.commit()

        return self._twilio.build_gather_twiml(
            prompt_text=reply,
            action_url=self._turn_action_url(call_id),
            silence_url=self._silence_action_url(call_id),
            language=active_lang,
            play_url=play_url,
        )

    def _try_verify_caller(self, *, db: Session, call_log: CallLog, utterance: str) -> bool:
        """Verify caller identity before revealing private student records."""
        lower = utterance.lower()
        compact = re.sub(r"\s+", "", lower)

        # Case A: Known phone number -> verify via Student ID (or last 3 digits) OR branch + graduation year
        if call_log.student_id:
            student = db.query(Student).filter(Student.student_id == call_log.student_id).first()
            if not student:
                return False
            sid_lower = student.student_id.lower()
            suffix = sid_lower[-3:]
            branch_match = student.branch.lower() in re.findall(r"[a-z]+", lower)
            year_match = str(student.graduation_year) in lower
            if sid_lower in compact or suffix in compact or (branch_match and year_match):
                call_log.caller_verified = True
                return True
            return False

        # Case B: Unknown phone number -> require Student ID AND (branch or graduation year)
        id_match = re.search(r"cc\s*20\d{5}", compact)
        if id_match:
            candidate_id = id_match.group(0).upper()
            student = db.query(Student).filter(Student.student_id == candidate_id).first()
            if student:
                branch_match = student.branch.lower() in re.findall(r"[a-z]+", lower)
                year_match = str(student.graduation_year) in lower
                if branch_match or year_match:
                    call_log.student_id = student.student_id
                    call_log.caller_verified = True
                    return True
        return False

    # ------------------------------------------------------------------
    # Silence & Status Callback Handling
    # ------------------------------------------------------------------
    async def handle_silence(self, *, db: Session, call_id: str) -> str:
        call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
        if not call_log:
            return self._twilio.build_hangup_twiml(message="Session ended. Goodbye.")

        lang = call_log.language_used or "English"
        is_hindi = lang.lower() in {"hindi", "hinglish"}
        call_log.silence_count = (call_log.silence_count or 0) + 1

        if call_log.silence_count >= 2:
            call_log.callback_requested = True
            call_log.outcome = "silence_callback_offered"
            closing = (
                "Lagta hai abhi baat karne ka sahi samay nahi hai. Hamare coordinator aapko callback kar lenge. Namaste!"
                if is_hindi
                else "It seems you may be busy right now. We have noted a callback option for you. Please call back anytime. Goodbye!"
            )
            self._append_call_transcript(call_log, "assistant", closing, lang)
            db.commit()
            self._memory.clear_session(call_id)
            play_url = await self._synthesize_play_url(closing, lang)
            return self._twilio.build_hangup_twiml(message=closing, language=lang, play_url=play_url)

        prompt = (
            "Kya aap mujhe sun pa rahe hain? Kripya apna sawal poochein, ya callback ke liye 9 dabayein."
            if is_hindi
            else "Are you still there? Please ask your placement or career question, or press 9 to request a callback."
        )
        self._append_call_transcript(call_log, "assistant", prompt, lang)
        db.commit()
        play_url = await self._synthesize_play_url(prompt, lang)
        return self._twilio.build_gather_twiml(
            prompt_text=prompt,
            action_url=self._turn_action_url(call_id),
            silence_url=self._silence_action_url(call_id),
            language=lang,
            play_url=play_url,
        )

    def handle_status_callback(
        self,
        *,
        db: Session,
        call_sid: str,
        call_status: str,
        call_duration: Optional[int] = None,
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> Optional[CallLog]:
        call_log = db.query(CallLog).filter(CallLog.twilio_call_sid == call_sid).first()
        if not call_log:
            return None

        call_log.status = call_status
        stamps = dict(call_log.stage_timestamps or {})
        stamps[f"status_{call_status}_at"] = _utcnow().isoformat()
        call_log.stage_timestamps = stamps

        if call_duration is not None:
            call_log.duration_seconds = call_duration
        if error_code or error_message:
            call_log.error_details = f"{error_code or ''} {error_message or ''}".strip()

        terminal_statuses = {"completed", "failed", "busy", "no-answer", "canceled"}
        if call_status in terminal_statuses:
            if call_log.outcome in {"pending", "dialing", "active"}:
                call_log.outcome = "successful" if call_status == "completed" else call_status
            if call_log.ended_at is None:
                call_log.ended_at = _utcnow()
            self._memory.clear_session(call_log.call_id)

            # Sync campaign recipient status & retry queue if part of a campaign
            if call_log.campaign_item_id and call_log.campaign_id:
                rec = (
                    db.query(CampaignRecipient)
                    .filter(CampaignRecipient.id == call_log.campaign_item_id)
                    .first()
                )
                camp = (
                    db.query(OutboundCampaign)
                    .filter(OutboundCampaign.campaign_id == call_log.campaign_id)
                    .first()
                )
                if rec and camp:
                    history = list(rec.retry_history or [])
                    if call_status == "completed":
                        rec.status = "completed"
                    elif (
                        camp.status == "running"
                        and is_retryable_call_error(error_code or call_status)
                        and rec.retry_count < camp.max_retries
                    ):
                        rec.retry_count += 1
                        backoff = min(
                            float(self._settings.outbound_max_retry_delay_seconds),
                            float(self._settings.outbound_retry_backoff_seconds) * (2 ** (rec.retry_count - 1)),
                        )
                        next_at = _utcnow() + timedelta(seconds=backoff)
                        rec.next_retry_at = next_at
                        rec.status = "retry_scheduled"
                        rec.last_error = f"Twilio status: {call_status}"
                        history.append(
                            {
                                "attempt": rec.retry_count,
                                "call_id": call_log.call_id,
                                "error_code": error_code or call_status,
                                "error_details": rec.last_error,
                                "backoff_seconds": backoff,
                                "scheduled_retry_at": next_at.isoformat(),
                                "timestamp": _utcnow().isoformat(),
                            }
                        )
                    else:
                        rec.status = "failed"
                        rec.last_error = call_log.error_details or f"Twilio status: {call_status}"
                        history.append(
                            {
                                "attempt": rec.retry_count + 1,
                                "call_id": call_log.call_id,
                                "error_code": error_code or call_status,
                                "error_details": rec.last_error,
                                "terminal": True,
                                "timestamp": _utcnow().isoformat(),
                            }
                        )
                    rec.retry_history = history

                    from app.workers.campaign_worker import refresh_campaign_counters

                    db.flush()
                    refresh_campaign_counters(db, camp.campaign_id)

        db.commit()
        db.refresh(call_log)
        return call_log
