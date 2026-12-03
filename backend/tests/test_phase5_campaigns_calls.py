"""Phase 5 test suite: Concurrent worker pool, retries, deduplication, call history, and failure recovery."""

import asyncio
import base64
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from twilio.base.exceptions import TwilioRestException

from app.core.config import Settings, get_settings
from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import create_app
from app.models.campaign import CampaignRecipient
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


class FakeGemini:
    def __init__(self, raise_exc: bool = False) -> None:
        self.raise_exc = raise_exc

    @property
    def is_configured(self) -> bool:
        return True

    @property
    def model_name(self) -> str:
        return "gemini-2.5-flash-mock"

    async def generate_text(self, **_kwargs):
        if self.raise_exc:
            raise RuntimeError("Simulated unexpected Gemini crash")
        return GeminiResult(ok=True, model=self.model_name, text="Grounded guidance response.")

    async def generate_json(self, **_kwargs):
        return GeminiResult(ok=True, model=self.model_name, parsed_json={"question": "Explain OOP."})


class ConcurrentMockTwilioService(TwilioService):
    """Simulated Twilio client that tracks concurrent in-flight calls without touching PSTN."""

    def __init__(self, settings: Settings, delay: float = 0.08, fail_code: str | None = None) -> None:
        super().__init__(settings=settings, rest_client=SimpleNamespace())
        self.delay = delay
        self.fail_code = fail_code
        self.in_flight = 0
        self.peak_in_flight = 0
        self.total_calls = 0
        self.lock = threading.Lock()
        self.sids: list[str] = []

    @property
    def is_configured(self) -> bool:
        return True

    async def initiate_outbound_call(self, *, to_number: str, twiml_url: str, status_callback_url: str, timeout: int = 30) -> TwilioCallResult:
        with self.lock:
            self.in_flight += 1
            self.total_calls += 1
            if self.in_flight > self.peak_in_flight:
                self.peak_in_flight = self.in_flight
            idx = self.total_calls

        try:
            await asyncio.sleep(self.delay)
            if self.fail_code:
                return TwilioCallResult(
                    ok=False,
                    status="failed",
                    error_code=self.fail_code,
                    error_message=f"Simulated error {self.fail_code}",
                )
            sid = f"CA_SIM_{idx:04d}"
            with self.lock:
                self.sids.append(sid)
            return TwilioCallResult(ok=True, call_sid=sid, status="queued")
        finally:
            with self.lock:
                self.in_flight -= 1


def _setup_env(tmp_path: Path, *, delay: float = 0.08, fail_code: str | None = None, gemini_crash: bool = False):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "test_phase5.db"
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
        sarvam_api_key="SARVAM_TEST_KEY",
        sarvam_max_retries=0,
        audio_cache_dir=str(audio_dir.as_posix()),
        twilio_account_sid="AC_TEST_000",
        twilio_auth_token="TWILIO_TEST_SECRET",
        twilio_phone_number="+15550001111",
        public_base_url="https://demo.ngrok-free.app",
        outbound_max_concurrency=5,
        outbound_rate_limit_per_minute=600,
        outbound_max_retries=2,
        outbound_retry_backoff_seconds=0.05,
    )

    twilio_svc = ConcurrentMockTwilioService(settings=settings, delay=delay, fail_code=fail_code)
    stt_svc = SarvamSTTService(
        settings=settings,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"transcript": "Hello", "language_code": "en-IN"}))
        ),
    )
    tts_svc = SarvamTTSService(
        settings=settings,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, json={"request_id": "1", "audios": [base64.b64encode(SAMPLE_WAV).decode("ascii")]})
            )
        ),
        audio_dir=audio_dir,
    )
    gemini_svc = FakeGemini(raise_exc=gemini_crash)
    memory = ConversationMemoryManager()
    faq_svc = FaqService()
    guidance_svc = CareerGuidanceService(gemini=gemini_svc, faq_service=faq_svc, memory=memory)
    mi_svc = MockInterviewService(gemini=gemini_svc, memory=memory)
    campaign_mgr = CampaignManager()

    def build_call_service() -> CallSessionService:
        return CallSessionService(
            twilio_service=twilio_svc,
            stt_service=stt_svc,
            tts_service=tts_svc,
            guidance_service=guidance_svc,
            mock_interview_service=mi_svc,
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
    app.dependency_overrides[get_twilio_service] = lambda: twilio_svc
    app.dependency_overrides[get_sarvam_stt_service] = lambda: stt_svc
    app.dependency_overrides[get_sarvam_tts_service] = lambda: tts_svc
    app.dependency_overrides[get_gemini_service] = lambda: gemini_svc
    app.dependency_overrides[get_memory_manager] = lambda: memory
    app.dependency_overrides[get_campaign_manager] = lambda: campaign_mgr

    return TestClient(app), TestingSessionLocal, twilio_svc, campaign_mgr, build_call_service


async def test_concurrent_worker_pool_at_least_five_and_cap_enforced(tmp_path: Path):
    client, SessionFactory, twilio_svc, campaign_mgr, build_call_service = _setup_env(tmp_path, delay=0.1)

    with client:
        # 12+ eligible consented students for DRV-2027-001
        create_resp = client.post(
            "/api/v1/campaigns",
            json={
                "name": "Concurrent 5x Test",
                "drive_code": "DRV-2027-001",
                "max_concurrency": 5,
                "rate_limit_per_minute": 600,
                "max_retries": 1,
            },
        )
        assert create_resp.status_code == 201
        camp = create_resp.json()
        cid = camp["campaign_id"]
        assert camp["total_recipients"] >= 10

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
            backoff_base_seconds=0.05,
        )

        # Verify >= 5 concurrent worker tasks executed simultaneously and NEVER exceeded max_concurrency=5
        assert twilio_svc.peak_in_flight == 5
        assert twilio_svc.total_calls == camp["total_recipients"]

        # Simulate Twilio status callbacks completing every call
        for sid in twilio_svc.sids:
            st = client.post("/api/v1/twilio/status", data={"CallSid": sid, "CallStatus": "completed", "CallDuration": "25"})
            assert st.status_code == 200

        stats = client.get(f"/api/v1/campaigns/{cid}/stats").json()
        assert stats["status"] == "completed"
        assert stats["completed_count"] == camp["total_recipients"]
        assert stats["progress_percent"] == 100.0

    # Also verify a smaller concurrency cap (max_concurrency=2) is strictly respected
    client2, SessionFactory2, twilio_svc2, campaign_mgr2, build_call_service2 = _setup_env(
        tmp_path / "cap2", delay=0.08
    )
    with client2:
        c2 = client2.post(
            "/api/v1/campaigns",
            json={
                "name": "Cap 2 Test",
                "student_ids": ["CC2027001", "CC2027002", "CC2027003", "CC2027004", "CC2027005"],
                "max_concurrency": 2,
                "rate_limit_per_minute": 600,
            },
        ).json()
        with SessionFactory2() as db:
            campaign_mgr2.start_campaign(
                db=db,
                campaign_id=c2["campaign_id"],
                call_service_factory=build_call_service2,
                session_factory=SessionFactory2,
                run_in_background=False,
            )
        await campaign_mgr2.run_campaign_worker(
            campaign_id=c2["campaign_id"],
            call_service_factory=build_call_service2,
            session_factory=SessionFactory2,
            backoff_base_seconds=0.02,
        )
        assert 1 <= twilio_svc2.peak_in_flight <= 2


def test_duplicate_prevention_consent_exclusion_and_pause_cancel(tmp_path: Path):
    client, SessionFactory, _, _, _ = _setup_env(tmp_path)

    with client:
        # Preview excludes non-consented students (CC2027013, CC2027022, CC2027029)
        prev = client.post(
            "/api/v1/campaigns/preview-eligible",
            json={
                "student_ids": ["CC2027001", "CC2027013", "CC2027022"],
                "include_ineligible": True,
            },
        ).json()
        assert prev["selected_count"] == 1
        assert prev["selected"][0]["student_id"] == "CC2027001"
        assert prev["excluded_count"] == 2

        # Idempotent creation prevents duplicate campaigns on repeated API requests
        payload = {
            "name": "Idempotent Campaign",
            "student_ids": ["CC2027001", "CC2027001", "CC2027002", "CC2027013"],
            "idempotency_key": "idem-key-001",
        }
        r1 = client.post("/api/v1/campaigns", json=payload)
        r2 = client.post("/api/v1/campaigns", json=payload)
        assert r1.status_code == 201 and r2.status_code == 201
        cid = r1.json()["campaign_id"]
        assert r2.json()["campaign_id"] == cid
        assert r1.json()["total_recipients"] == 2  # deduplicated + consent-checked

        # Adding duplicate student IDs via /students skips duplicates
        add_res = client.post(
            f"/api/v1/campaigns/{cid}/students",
            json={"student_ids": ["CC2027001", "CC2027003", "CC2027029"]},
        ).json()
        assert add_res == {"added": 1, "skipped_duplicate": 1, "skipped_no_consent": 1}

        # DB UniqueConstraint prevents duplicate (campaign_id, student_id) even at ORM level
        with SessionFactory() as db:
            db.add(CampaignRecipient(campaign_id=cid, student_id="CC2027001", phone_number="+919000000101"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

        # Pause and cancel campaign cancels pending recipients
        paused = client.post(f"/api/v1/campaigns/{cid}/pause")
        assert paused.status_code == 200
        assert paused.json()["status"] == "paused"

        cancelled = client.post(f"/api/v1/campaigns/{cid}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["cancelled_count"] == 3
        assert cancelled.json()["pending_count"] == 0

        # Worker health endpoint
        wh = client.get("/api/v1/campaigns/worker-health")
        assert wh.status_code == 200
        assert wh.json()["config"]["max_concurrency"] >= 5


async def test_retry_backoff_non_retryable_and_status_retry(tmp_path: Path):
    # 1. Transient failure -> retries up to max_retries=2 then fails
    client, SessionFactory, twilio_svc, campaign_mgr, build_call_service = _setup_env(
        tmp_path / "transient", delay=0.01, fail_code="twilio_503"
    )
    with client:
        camp = client.post(
            "/api/v1/campaigns",
            json={"name": "Retry Exhaustion", "student_ids": ["CC2027001"], "max_retries": 2},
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
            backoff_base_seconds=0.02,
        )
        assert twilio_svc.total_calls == 3  # 1 initial + 2 retries
        detail = client.get(f"/api/v1/campaigns/{cid}").json()
        assert detail["failed_count"] == 1
        assert detail["recipients"][0]["retry_count"] == 2
        assert len(detail["recipients"][0]["retry_history"]) == 3

        retries_ep = client.get(f"/api/v1/campaigns/{cid}/retries").json()
        assert retries_ep["total_with_retries_or_errors"] == 1

    # 2. Non-retryable error (twilio_21211 invalid number) -> fails immediately without retries
    c_nr, sf_nr, tw_nr, mgr_nr, bcs_nr = _setup_env(
        tmp_path / "nonretry", delay=0.01, fail_code="twilio_21211"
    )
    with c_nr:
        camp_nr = c_nr.post(
            "/api/v1/campaigns",
            json={"name": "Invalid Phone", "student_ids": ["CC2027001"], "max_retries": 3},
        ).json()
        with sf_nr() as db:
            mgr_nr.start_campaign(
                db=db,
                campaign_id=camp_nr["campaign_id"],
                call_service_factory=bcs_nr,
                session_factory=sf_nr,
                run_in_background=False,
            )
        await mgr_nr.run_campaign_worker(
            campaign_id=camp_nr["campaign_id"],
            call_service_factory=bcs_nr,
            session_factory=sf_nr,
            backoff_base_seconds=0.02,
        )
        assert tw_nr.total_calls == 1
        assert c_nr.get(f"/api/v1/campaigns/{camp_nr['campaign_id']}").json()["failed_count"] == 1


def test_call_history_search_pagination_admin_auth_and_turn_fallback(tmp_path: Path):
    client, _, _, _, _ = _setup_env(tmp_path, gemini_crash=True)

    with client:
        # Inbound call + turn where Gemini raises unexpectedly -> returns fallback TwiML (200), not 500
        client.post(
            "/api/v1/twilio/inbound",
            data={"CallSid": "CA_HIST_1", "From": "+919000000101", "To": "+15550001111"},
        )
        calls = client.get("/api/v1/calls", params={"student_id": "CC2027001"}).json()["items"]
        assert len(calls) == 1
        call_id = calls[0]["call_id"]

        turn_resp = client.post(
            f"/api/v1/twilio/turn/{call_id}",
            data={"SpeechResult": "Tell me about Java placements"},
        )
        assert turn_resp.status_code == 200
        assert "<Gather" in turn_resp.text

        # Complete call via status callback
        client.post(
            "/api/v1/twilio/status",
            data={"CallSid": "CA_HIST_1", "CallStatus": "completed", "CallDuration": "30"},
        )

        # Search, filter by date/type/status, transcript, retries, summary
        today_str = datetime.now(timezone.utc).date().isoformat()
        hist = client.get(
            "/api/v1/calls",
            params={
                "q": "9000000101",
                "call_type": "inbound",
                "status": "completed",
                "date_from": today_str,
                "date_to": today_str,
                "skip": 0,
                "limit": 10,
            },
        ).json()
        assert hist["total"] == 1
        item = hist["items"][0]
        assert item["error_details"] and "turn_fallback" in item["error_details"]
        assert item["total_processing_ms"] is not None

        tr = client.get(f"/api/v1/calls/{call_id}/transcript").json()
        assert len(tr["transcript"]) >= 2

        ret = client.get(f"/api/v1/calls/{call_id}/retries").json()
        assert ret["call_id"] == call_id

        summary = client.get("/api/v1/calls/summary").json()
        assert summary["total_calls"] == 1
        assert summary["inbound_calls"] == 1
        assert summary["successful_calls"] == 1

        # Admin API key protection when ADMIN_API_KEY is configured
        settings = get_settings()
        old_key = settings.admin_api_key
        settings.admin_api_key = "top_secret_admin_token"
        try:
            unauth = client.get("/api/v1/campaigns")
            assert unauth.status_code == 401
            wrong = client.get("/api/v1/campaigns", headers={"X-Admin-API-Key": "wrong"})
            assert wrong.status_code == 401
            ok = client.get("/api/v1/campaigns", headers={"X-Admin-API-Key": "top_secret_admin_token"})
            assert ok.status_code == 200
        finally:
            settings.admin_api_key = old_key


def test_campaign_scheduling_and_american_english_voice(tmp_path: Path):
    from datetime import datetime, timedelta, timezone

    client, SessionFactory, _, campaign_mgr, build_call_service = _setup_env(tmp_path)

    with client:
        past_time = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
        sched_resp = client.post(
            "/api/v1/campaigns",
            json={
                "name": "Scheduled Drive Reminder",
                "student_ids": ["CC2027001"],
                "scheduled_at": past_time,
            },
        )
        assert sched_resp.status_code == 201
        camp = sched_resp.json()
        assert camp["status"] == "scheduled"
        assert camp["scheduled_at"] is not None

        # Reschedule via /schedule endpoint
        future_time = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        resched = client.post(
            f"/api/v1/campaigns/{camp['campaign_id']}/schedule",
            json={"scheduled_at": future_time},
        )
        assert resched.status_code == 200
        assert resched.json()["status"] == "scheduled"

        # Set scheduled_at back to past & verify dispatcher starts it
        client.post(
            f"/api/v1/campaigns/{camp['campaign_id']}/schedule",
            json={"scheduled_at": past_time},
        )
        with SessionFactory() as db:
            started_ids = campaign_mgr.dispatch_due_scheduled_campaigns(
                db=db,
                call_service_factory=build_call_service,
                session_factory=SessionFactory,
                run_in_background=False,
            )
            assert camp["campaign_id"] in started_ids

        # Verify English Twilio <Say> defaults to gentle female American English voice
        inb = client.post(
            "/api/v1/twilio/inbound",
            data={"CallSid": "CA_VOICE_US", "From": "+919000000101", "To": "+15550001111"},
        )
        assert inb.status_code == 200
        assert 'language="en-US"' in inb.text
        assert 'voice="Polly.Joanna-Neural"' in inb.text
