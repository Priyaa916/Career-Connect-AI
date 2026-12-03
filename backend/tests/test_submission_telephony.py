"""Submission Telephony Test Suite (SIMULATED / MOCKED).

IMPORTANT: All tests in this module exercise CareerConnect AI's telephony
orchestration, webhook handlers, call logging, concurrency pool, and retry logic
against mocked Twilio REST clients, mocked Sarvam STT/TTS HTTP transports, and
mocked Gemini responses using isolated temporary SQLite databases.

NO real PSTN calls, SMS, or external network requests are placed by this suite.
Real-world Twilio trial/paid PSTN calling remains pending live Twilio credentials
and public webhook configuration.
"""

import asyncio
import base64
import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from twilio.base.exceptions import TwilioRestException
from twilio.request_validator import RequestValidator

from app.core.config import Settings
from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import create_app
from app.services.call_session_service import CallSessionService
from app.services.career_guidance_service import CareerGuidanceService
from app.services.faq_service import FaqService
from app.services.gemini_service import GeminiResult, get_gemini_service
from app.services.memory_service import ConversationMemoryManager, get_memory_manager
from app.services.mock_interview_service import MockInterviewService
from app.services.twilio_service import TwilioCallResult, TwilioService, get_twilio_service
from app.voice.sarvam_stt import SarvamSTTService, get_sarvam_stt_service
from app.voice.sarvam_tts import SarvamTTSService, get_sarvam_tts_service
from app.workers.campaign_worker import CampaignManager, get_campaign_manager

SAMPLE_WAV = b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"


class FakeGeminiTelephony:
    """Deterministic Gemini mock producing language-matched grounded replies."""

    @property
    def is_configured(self) -> bool:
        return True

    @property
    def model_name(self) -> str:
        return "gemini-2.5-flash-simulated"

    async def generate_text(
        self,
        *,
        system_instruction: str,
        prompt: str,
        history=None,
        temperature: float = 0.4,
        response_mime_type=None,
    ):
        if "Reply in Hindi" in system_instruction or "Reply in Hinglish" in system_instruction:
            return GeminiResult(
                ok=True,
                model=self.model_name,
                text="Aap ApexNova Systems (11.5 LPA) aur CloudCraft Digital ke liye eligible hain.",
            )
        if '"student_id": null' in prompt:
            return GeminiResult(
                ok=True,
                model=self.model_name,
                text="General placement guidance: strengthen DSA, OOP, SQL, and one full-stack project.",
            )
        return GeminiResult(
            ok=True,
            model=self.model_name,
            text="You are eligible for ApexNova Systems (11.5 LPA) and VortexAI Labs (15.0 LPA).",
        )

    async def generate_json(self, *, system_instruction: str, prompt: str, history=None, temperature: float = 0.3):
        return GeminiResult(
            ok=True,
            model=self.model_name,
            parsed_json={"question": "Walk me through your final-year project architecture."},
        )


class SimulatedTwilioRestClient:
    """Mock Twilio REST client supporting success, TwilioRestException, and TimeoutError."""

    def __init__(self, *, mode: str = "ok", fail_until_attempt: int = 0) -> None:
        self.mode = mode  # "ok" | "rest_error" | "timeout"
        self.fail_until_attempt = fail_until_attempt
        self.attempts = 0
        self.created_calls: list[dict] = []
        self.calls = self

    def create(self, **kwargs):
        self.attempts += 1
        if self.attempts <= self.fail_until_attempt:
            if self.mode == "timeout":
                raise TimeoutError("Simulated Twilio API socket timeout")
            raise TwilioRestException(status=503, uri="/Calls", msg="Simulated transient Twilio gateway error")
        if self.mode == "rest_error":
            raise TwilioRestException(status=400, uri="/Calls", msg="Simulated unverified destination number")
        if self.mode == "timeout":
            raise TimeoutError("Simulated Twilio REST API timeout")

        self.created_calls.append(kwargs)
        sid = f"CA_SIM_REST_{self.attempts:04d}"
        return SimpleNamespace(sid=sid, status="queued")


class ConcurrentSimulatedTwilioService(TwilioService):
    """Simulated TwilioService measuring exact peak concurrent outbound calls."""

    def __init__(
        self,
        settings: Settings,
        *,
        delay: float = 0.08,
        transient_failures: int = 0,
        failure_mode: str = "error",
    ) -> None:
        super().__init__(settings=settings, rest_client=SimpleNamespace())
        self.delay = delay
        self.transient_failures = transient_failures
        self.failure_mode = failure_mode
        self.in_flight = 0
        self.peak_in_flight = 0
        self.attempts_total = 0
        self.lock = threading.Lock()
        self.sids: list[str] = []

    @property
    def is_configured(self) -> bool:
        return True

    async def initiate_outbound_call(
        self,
        *,
        to_number: str,
        twiml_url: str,
        status_callback_url: str,
        timeout: int = 30,
    ) -> TwilioCallResult:
        with self.lock:
            self.in_flight += 1
            self.attempts_total += 1
            if self.in_flight > self.peak_in_flight:
                self.peak_in_flight = self.in_flight
            attempt_no = self.attempts_total

        try:
            await asyncio.sleep(self.delay)
            if attempt_no <= self.transient_failures:
                if self.failure_mode == "timeout":
                    return TwilioCallResult(
                        ok=False,
                        status="failed",
                        error_code="TIMEOUT",
                        error_message="Simulated Twilio API request timeout",
                    )
                return TwilioCallResult(
                    ok=False,
                    status="failed",
                    error_code="30008",
                    error_message="Simulated transient carrier congestion",
                )

            sid = f"CA_SIM_POOL_{attempt_no:04d}"
            with self.lock:
                self.sids.append(sid)
            return TwilioCallResult(ok=True, call_sid=sid, status="queued")
        finally:
            with self.lock:
                self.in_flight -= 1


def _build_test_harness(
    tmp_path: Path,
    *,
    validate_webhooks: bool = False,
    rest_mode: str = "ok",
    concurrent_service: ConcurrentSimulatedTwilioService | None = None,
    stt_lang: str = "en-IN",
    stt_transcript: str = "Am I eligible for upcoming drives?",
):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "submission_telephony.db"
    audio_dir = tmp_path / "audio_cache"

    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(test_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    from app.models import call_log, campaign, mock_interview, placement, student  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_database(db)

    settings = Settings(
        sarvam_api_key="SARVAM_SIMULATED_KEY",
        sarvam_max_retries=0,
        audio_cache_dir=str(audio_dir.as_posix()),
        twilio_account_sid="AC_SIMULATED_0000000000000000000000",
        twilio_auth_token="simulated_twilio_auth_secret",
        twilio_phone_number="+15550009999",
        twilio_validate_webhooks=validate_webhooks,
        use_sarvam_tts_for_english_calls=True,
        public_base_url="https://simulated-webhook.example.invalid",
        outbound_max_concurrency=3,
        outbound_rate_limit_per_minute=600,
        outbound_max_retries=2,
        outbound_retry_backoff_seconds=0.02,
    )

    rest_client = SimulatedTwilioRestClient(mode=rest_mode)
    twilio_service = concurrent_service or TwilioService(settings=settings, rest_client=rest_client)
    stt_service = SarvamSTTService(
        settings=settings,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, json={"transcript": stt_transcript, "language_code": stt_lang})
            )
        ),
    )
    tts_service = SarvamTTSService(
        settings=settings,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200,
                    json={"request_id": "sim-tts-1", "audios": [base64.b64encode(SAMPLE_WAV).decode("ascii")]},
                )
            )
        ),
        audio_dir=audio_dir,
    )
    gemini_service = FakeGeminiTelephony()
    memory = ConversationMemoryManager()
    faq_service = FaqService()
    guidance_service = CareerGuidanceService(gemini=gemini_service, faq_service=faq_service, memory=memory)
    interview_service = MockInterviewService(gemini=gemini_service, memory=memory)
    campaign_mgr = CampaignManager()

    def build_call_service() -> CallSessionService:
        return CallSessionService(
            twilio_service=twilio_service,
            stt_service=stt_service,
            tts_service=tts_service,
            guidance_service=guidance_service,
            mock_interview_service=interview_service,
            memory=memory,
        )

    app = create_app(seed_on_startup=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_twilio_service] = lambda: twilio_service
    app.dependency_overrides[get_sarvam_stt_service] = lambda: stt_service
    app.dependency_overrides[get_sarvam_tts_service] = lambda: tts_service
    app.dependency_overrides[get_gemini_service] = lambda: gemini_service
    app.dependency_overrides[get_memory_manager] = lambda: memory
    app.dependency_overrides[get_campaign_manager] = lambda: campaign_mgr

    return TestClient(app), TestingSessionLocal, twilio_service, campaign_mgr, build_call_service, settings


def test_simulated_inbound_call_english_and_hindi_workflows(tmp_path: Path):
    """Verify simulated inbound calls verify student ID, converse in English & Hindi, and persist call logs."""
    client, _sf, _tw, _cm, _bcs, _settings = _build_test_harness(tmp_path)

    with client:
        # 1. Verified caller identified by seeded phone number (+919000000101 -> CC2027001)
        inbound = client.post(
            "/api/v1/twilio/inbound",
            data={"CallSid": "CA_SIM_IN_EN_01", "From": "+919000000101", "To": "+15550009999"},
        )
        assert inbound.status_code == 200
        assert "<Gather" in inbound.text
        call_id_en = inbound.text.split("/api/v1/twilio/turn/")[1].split('"')[0]

        # English conversation turn
        turn_en = client.post(
            f"/api/v1/twilio/turn/{call_id_en}",
            data={"SpeechResult": "Am I eligible for upcoming placement drives?"},
        )
        assert turn_en.status_code == 200
        assert "<Play>" in turn_en.text or "<Say" in turn_en.text

        # Hindi conversation turn on the same inbound call
        turn_hi = client.post(
            f"/api/v1/twilio/turn/{call_id_en}",
            data={"SpeechResult": "Kripya mujhe Hindi mein bataye meri eligibility kya hai"},
        )
        assert turn_hi.status_code == 200
        assert "ApexNova Systems" in turn_hi.text or "<Play>" in turn_hi.text

        # Twilio status webhook completes call
        status = client.post(
            "/api/v1/twilio/status",
            data={"CallSid": "CA_SIM_IN_EN_01", "CallStatus": "completed", "CallDuration": "48"},
        )
        assert status.status_code == 200
        assert status.json()["matched_call_id"] == call_id_en

        # Check persisted CallLog and transcript turns
        log_resp = client.get(f"/api/v1/calls/{call_id_en}")
        assert log_resp.status_code == 200
        detail = log_resp.json()
        assert detail["call_type"] == "inbound"
        assert detail["student_id"] == "CC2027001"
        assert detail["status"] == "completed"
        assert detail["duration_seconds"] == 48
        assert len(detail["transcript"]) >= 4


def test_simulated_outbound_call_english_and_hindi(tmp_path: Path):
    """Verify simulated outbound call creation, personalized TwiML, Hindi turn, and transcript logging."""
    client, _sf, twilio_svc, _cm, _bcs, _settings = _build_test_harness(tmp_path)

    with client:
        out_resp = client.post(
            "/api/v1/twilio/outbound/call",
            json={
                "student_id": "CC2027002",
                "drive_code": "DRV-2027-001",
                "purpose": "placement_notification",
            },
        )
        assert out_resp.status_code == 200
        payload = out_resp.json()
        assert payload["ok"] is True
        call_id = payload["call_id"]
        call_sid = payload["twilio_call_sid"]
        assert call_sid.startswith("CA_SIM_REST_")

        # Outbound TwiML answer webhook
        twiml = client.post(f"/api/v1/twilio/outbound/twiml/{call_id}", data={"CallSid": call_sid})
        assert twiml.status_code == 200
        assert "<Gather" in twiml.text

        # Student asks a follow-up question in Hindi/Hinglish
        turn_hi = client.post(
            f"/api/v1/twilio/turn/{call_id}",
            data={"SpeechResult": "Hindi mein bataiye kya main ApexNova Systems ke liye eligible hoon?"},
        )
        assert turn_hi.status_code == 200
        assert "<Gather" in turn_hi.text

        # Student says goodbye in English -> Hangup TwiML
        bye = client.post(f"/api/v1/twilio/turn/{call_id}", data={"SpeechResult": "Thank you goodbye"})
        assert bye.status_code == 200
        assert "<Hangup" in bye.text

        status = client.post(
            "/api/v1/twilio/status",
            data={"CallSid": call_sid, "CallStatus": "completed", "CallDuration": "35"},
        )
        assert status.status_code == 200

        detail_resp = client.get(f"/api/v1/calls/{call_id}")
        assert detail_resp.status_code == 200
        detail_data = detail_resp.json()
        assert detail_data["student_id"] == "CC2027002"
        assert detail_data["call_type"] == "outbound"
        assert detail_data["status"] == "completed"

        transcript_resp = client.get(f"/api/v1/calls/{call_id}/transcript")
        assert transcript_resp.status_code == 200
        t_data = transcript_resp.json()
        assert t_data["student_id"] == "CC2027002"
        assert len(t_data["transcript"]) >= 4


async def test_simulated_three_simultaneous_outbound_calls(tmp_path: Path):
    """Verify 3 simultaneous outbound calls run concurrently (peak == 3) and create 3 call logs."""
    settings_stub = Settings(
        twilio_account_sid="AC_SIM",
        twilio_auth_token="SECRET",
        twilio_phone_number="+15550009999",
        public_base_url="https://simulated-webhook.example.invalid",
    )
    concurrent_tw = ConcurrentSimulatedTwilioService(settings=settings_stub, delay=0.12)
    client, SessionFactory, _tw, campaign_mgr, build_call_service, _settings = _build_test_harness(
        tmp_path,
        concurrent_service=concurrent_tw,
    )

    with client:
        c_resp = client.post(
            "/api/v1/campaigns",
            json={
                "name": "Submission 3 Simultaneous Outbound Calls",
                "student_ids": ["CC2027001", "CC2027002", "CC2027003"],
                "max_concurrency": 3,
                "rate_limit_per_minute": 600,
                "max_retries": 1,
            },
        )
        assert c_resp.status_code == 201
        cid = c_resp.json()["campaign_id"]
        assert c_resp.json()["total_recipients"] == 3

        with SessionFactory() as db:
            campaign_mgr.start_campaign(
                db=db,
                campaign_id=cid,
                call_service_factory=build_call_service,
                session_factory=SessionFactory,
                run_in_background=False,
            )

        await campaign_mgr.run_campaign_worker(
            campaign_id=cid,
            call_service_factory=build_call_service,
            session_factory=SessionFactory,
            backoff_base_seconds=0.01,
        )

        # Peak concurrency must reach exactly 3 for 3 simultaneous outbound calls
        assert concurrent_tw.peak_in_flight == 3
        assert len(concurrent_tw.sids) == 3

        for sid in concurrent_tw.sids:
            st = client.post(
                "/api/v1/twilio/status",
                data={"CallSid": sid, "CallStatus": "completed", "CallDuration": "30"},
            )
            assert st.status_code == 200

        stats = client.get(f"/api/v1/campaigns/{cid}/stats").json()
        assert stats["status"] == "completed"
        assert stats["completed_count"] == 3
        assert stats["failed_count"] == 0

        calls_list = client.get("/api/v1/calls", params={"call_type": "outbound", "status": "completed"}).json()
        assert calls_list["total"] == 3


async def test_simulated_failed_calls_timeouts_retries_and_status_errors(tmp_path: Path):
    """Verify simulated Twilio timeouts, REST errors, automatic retries, and failure call logging."""
    # Case A: REST TimeoutError on single outbound call
    client_to, _sf, _tw, _cm, _bcs, _settings = _build_test_harness(tmp_path / "timeout", rest_mode="timeout")
    with client_to:
        fail_resp = client_to.post("/api/v1/twilio/outbound/call", json={"student_id": "CC2027001"})
        assert fail_resp.status_code == 200
        body = fail_resp.json()
        assert body["ok"] is False
        assert body["status"] == "failed"
        assert "timeout" in (body["error_message"] or "").lower()

        logged = client_to.get(f"/api/v1/calls/{body['call_id']}").json()
        assert logged["status"] == "failed"
        assert logged["outcome"].startswith("failed")
        assert "timeout" in (logged["error_details"] or "").lower()

    # Case B: Transient timeout on first campaign call followed by automatic retry recovery
    settings_stub = Settings(
        twilio_account_sid="AC_SIM",
        twilio_auth_token="SECRET",
        twilio_phone_number="+15550009999",
        public_base_url="https://simulated-webhook.example.invalid",
    )
    retry_tw = ConcurrentSimulatedTwilioService(
        settings=settings_stub,
        delay=0.02,
        transient_failures=1,
        failure_mode="timeout",
    )
    client_r, SessionFactory, _tw2, campaign_mgr, build_call_service, _settings2 = _build_test_harness(
        tmp_path / "retry",
        concurrent_service=retry_tw,
    )

    with client_r:
        camp = client_r.post(
            "/api/v1/campaigns",
            json={
                "name": "Simulated Timeout Retry Recovery",
                "student_ids": ["CC2027004"],
                "max_concurrency": 1,
                "rate_limit_per_minute": 600,
                "max_retries": 1,
            },
        ).json()
        cid = camp["campaign_id"]

        with SessionFactory() as db:
            campaign_mgr.start_campaign(
                db=db,
                campaign_id=cid,
                call_service_factory=build_call_service,
                session_factory=SessionFactory,
                run_in_background=False,
            )

        await campaign_mgr.run_campaign_worker(
            campaign_id=cid,
            call_service_factory=build_call_service,
            session_factory=SessionFactory,
            backoff_base_seconds=0.01,
        )

        # First attempt timed out, second attempt succeeded
        assert retry_tw.attempts_total == 2
        assert len(retry_tw.sids) == 1

        retries = client_r.get(f"/api/v1/campaigns/{cid}/retries").json()
        assert retries["total_with_retries_or_errors"] == 1
        assert len(retries["items"]) == 1
        assert retries["items"][0]["retry_count"] == 1
        assert "TIMEOUT" in str(retries["items"][0])

        # Case C: Mid-call status webhook reports carrier error after initiation
        err_status = client_r.post(
            "/api/v1/twilio/status",
            data={
                "CallSid": retry_tw.sids[0],
                "CallStatus": "failed",
                "CallDuration": "0",
                "ErrorCode": "30008",
                "ErrorMessage": "Simulated unreachable handset",
            },
        )
        assert err_status.status_code == 200
        err_calls = client_r.get("/api/v1/calls", params={"student_id": "CC2027004", "status": "failed"}).json()
        assert err_calls["total"] >= 1
        assert "30008" in (err_calls["items"][0]["error_details"] or "")
        stats = client_r.get(f"/api/v1/campaigns/{cid}/stats").json()
        assert stats["failed_count"] == 1


def test_simulated_webhook_signature_enforcement(tmp_path: Path):
    """Verify Twilio HMAC-SHA1 X-Twilio-Signature validation blocks spoofed webhooks."""
    client, _sf, _tw, _cm, _bcs, settings = _build_test_harness(tmp_path, validate_webhooks=True)

    with client:
        # Missing or bad signature must be rejected with 403
        spoofed = client.post(
            "/api/v1/twilio/inbound",
            data={"CallSid": "CA_SPOOF_1", "From": "+919000000101", "To": "+15550009999"},
            headers={"X-Twilio-Signature": "invalid-signature"},
        )
        assert spoofed.status_code == 403

        # Valid Twilio signature is accepted
        form_data = {"CallSid": "CA_VALID_SIG_1", "From": "+919000000101", "To": "+15550009999"}
        url = "https://simulated-webhook.example.invalid/api/v1/twilio/inbound"
        valid_sig = RequestValidator(settings.twilio_auth_token).compute_signature(url, form_data)

        valid_resp = client.post(
            "/api/v1/twilio/inbound",
            data=form_data,
            headers={"X-Twilio-Signature": valid_sig},
        )
        assert valid_resp.status_code == 200
        assert "<Gather" in valid_resp.text
