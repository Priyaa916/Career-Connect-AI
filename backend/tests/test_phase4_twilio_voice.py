"""Phase 4 test suite: Twilio Voice inbound/outbound calls, webhook security, verification & audio codec."""

import base64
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
from app.services.gemini_service import GeminiResult, get_gemini_service
from app.services.memory_service import ConversationMemoryManager, get_memory_manager
from app.services.twilio_service import TwilioService, get_twilio_service
from app.voice.audio_codec import mulaw_to_wav_bytes, wav_bytes_to_mulaw
from app.voice.sarvam_stt import SarvamSTTService, get_sarvam_stt_service
from app.voice.sarvam_tts import SarvamTTSService, get_sarvam_tts_service

SAMPLE_WAV = b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"


class FakeGeminiForTwilio:
    @property
    def is_configured(self) -> bool:
        return True

    @property
    def model_name(self) -> str:
        return "gemini-2.5-flash-mock"

    async def generate_text(self, *, system_instruction: str, prompt: str, history=None, temperature: float = 0.4, response_mime_type=None):
        if "Reply in Hindi" in system_instruction or "Reply in Hinglish" in system_instruction:
            return GeminiResult(ok=True, model=self.model_name, text="Aap ApexNova Systems aur CloudCraft Digital ke liye eligible hain.")
        if '"student_id": null' in prompt:
            return GeminiResult(ok=True, model=self.model_name, text="General Java guidance: practise Core Java, OOP, Spring Boot, SQL, and DSA.")
        return GeminiResult(ok=True, model=self.model_name, text="You are eligible for ApexNova Systems (11.5 LPA) and VortexAI Labs (15.0 LPA).")

    async def generate_json(self, *, system_instruction: str, prompt: str, history=None, temperature: float = 0.3):
        return GeminiResult(ok=True, model=self.model_name, parsed_json={"question": "Explain HashMap internals in Java."})


class FakeTwilioRestClient:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.created_calls: list[dict] = []
        self.calls = self

    def create(self, **kwargs):
        if self.fail:
            raise TwilioRestException(status=400, uri="/Calls", msg="Invalid phone number")
        self.created_calls.append(kwargs)
        return SimpleNamespace(sid="CA_TEST_1234567890", status="queued")


def _build_twilio_client(tmp_path: Path, *, validate_webhooks: bool = False, twilio_fail: bool = False):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "test_phase4.db"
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

    from app.models import call_log, mock_interview, placement, student  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_database(db)

    settings = Settings(
        sarvam_api_key="SARVAM_TEST_KEY",
        sarvam_max_retries=0,
        audio_cache_dir=str(audio_dir.as_posix()),
        twilio_account_sid="AC_TEST_0000000000000000000000000000",
        twilio_auth_token="test_twilio_auth_token_secret",
        twilio_phone_number="+15550009999",
        twilio_validate_webhooks=validate_webhooks,
        use_sarvam_tts_for_english_calls=True,
        public_base_url="https://demo.ngrok-free.app",
    )

    stt_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"transcript": "Mujhe Java placement batao", "language_code": "hi-IN"})
        )
    )
    tts_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={"request_id": "tts-1", "audios": [base64.b64encode(SAMPLE_WAV).decode("ascii")]},
            )
        )
    )

    twilio_rest = FakeTwilioRestClient(fail=twilio_fail)
    twilio_service = TwilioService(settings=settings, rest_client=twilio_rest)
    stt_service = SarvamSTTService(settings=settings, http_client=stt_client)
    tts_service = SarvamTTSService(settings=settings, http_client=tts_client, audio_dir=audio_dir)
    memory = ConversationMemoryManager()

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
    app.dependency_overrides[get_gemini_service] = lambda: FakeGeminiForTwilio()
    app.dependency_overrides[get_memory_manager] = lambda: memory

    return TestClient(app), twilio_rest, memory, settings


def test_audio_codec_mulaw_roundtrip():
    wav_in = mulaw_to_wav_bytes(b"\xff\x7f\x00\x80" * 20, sample_rate=8000)
    assert wav_in[:4] == b"RIFF"
    mulaw_out = wav_bytes_to_mulaw(wav_in, target_rate=8000)
    assert len(mulaw_out) == 80


def test_twilio_webhook_signature_validation(tmp_path: Path):
    client, _, _, settings = _build_twilio_client(tmp_path, validate_webhooks=True)
    form_data = {"CallSid": "CA999", "From": "+919000000101", "To": "+15550009999"}

    with client:
        # Missing signature -> 403
        bad_resp = client.post("/api/v1/twilio/inbound", data=form_data)
        assert bad_resp.status_code == 403

        # Valid signature computed against public_base_url -> 200 TwiML
        validator = RequestValidator(settings.twilio_auth_token)
        sig = validator.compute_signature("https://demo.ngrok-free.app/api/v1/twilio/inbound", form_data)
        ok_resp = client.post(
            "/api/v1/twilio/inbound",
            data=form_data,
            headers={"X-Twilio-Signature": sig},
        )
        assert ok_resp.status_code == 200
        assert "<Gather" in ok_resp.text


def test_outbound_call_consent_twiml_turn_and_status(tmp_path: Path):
    client, twilio_rest, memory, _ = _build_twilio_client(tmp_path)

    with client:
        # Consent=False student (CC2027013) must be blocked with 403
        no_consent = client.post(
            "/api/v1/twilio/outbound/call",
            json={"student_id": "CC2027013", "drive_code": "DRV-2027-001"},
        )
        assert no_consent.status_code == 403
        assert len(twilio_rest.created_calls) == 0

        # Consented student (CC2027001) initiates outbound call
        out_resp = client.post(
            "/api/v1/twilio/outbound/call",
            json={"student_id": "CC2027001", "drive_code": "DRV-2027-001", "purpose": "placement_notification"},
        )
        assert out_resp.status_code == 200
        out_data = out_resp.json()
        assert out_data["ok"] is True
        assert out_data["twilio_call_sid"] == "CA_TEST_1234567890"
        call_id = out_data["call_id"]

        # Twilio fetches outbound TwiML (Sarvam TTS <Play> inside <Gather>)
        twiml_resp = client.post(
            f"/api/v1/twilio/outbound/twiml/{call_id}",
            data={"CallSid": "CA_TEST_1234567890"},
        )
        assert twiml_resp.status_code == 200
        assert "<Gather" in twiml_resp.text
        assert "<Play>https://demo.ngrok-free.app/api/v1/voice/audio/" in twiml_resp.text

        # Student asks a follow-up question in Hinglish during the outbound call
        turn_resp = client.post(
            f"/api/v1/twilio/turn/{call_id}",
            data={"SpeechResult": "Mujhe ApexNova ke assessment date aur preparation batao"},
        )
        assert turn_resp.status_code == 200
        assert "<Gather" in turn_resp.text

        # Status callback marks call completed & clears memory
        status_resp = client.post(
            "/api/v1/twilio/status",
            data={"CallSid": "CA_TEST_1234567890", "CallStatus": "completed", "CallDuration": "55"},
        )
        assert status_resp.status_code == 200
        assert status_resp.json()["matched_call_id"] == call_id
        assert memory.get(call_id) is None

        # Verify persisted CallLog
        log_resp = client.get(f"/api/v1/twilio/calls/{call_id}")
        assert log_resp.status_code == 200
        log_data = log_resp.json()
        assert log_data["status"] == "completed"
        assert log_data["duration_seconds"] == 55
        assert len(log_data["transcript"]) >= 3

    # Twilio REST exception handled gracefully
    fail_client, _, _, _ = _build_twilio_client(tmp_path / "fail", twilio_fail=True)
    with fail_client:
        err_resp = fail_client.post("/api/v1/twilio/outbound/call", json={"student_id": "CC2027001"})
        assert err_resp.status_code == 200
        assert err_resp.json()["ok"] is False
        assert err_resp.json()["status"] == "failed"


def test_inbound_verification_general_guidance_silence_and_callback(tmp_path: Path):
    client, _, memory, _ = _build_twilio_client(tmp_path)

    with client:
        # 1. Registered caller (+919000000101 -> CC2027001) starts unverified
        inb = client.post(
            "/api/v1/twilio/inbound",
            data={"CallSid": "CA_IN_001", "From": "+919000000101", "To": "+15550009999"},
        )
        assert inb.status_code == 200
        assert "<Gather" in inb.text

        calls = client.get("/api/v1/twilio/calls", params={"call_type": "inbound"}).json()
        call_id = calls[0]["call_id"]
        assert calls[0]["caller_verified"] is False

        # Ask general question before verifying -> does NOT unlock personal profile
        q_unverified = client.post(
            f"/api/v1/twilio/turn/{call_id}",
            data={"SpeechResult": "Am I eligible for companies?"},
        )
        assert q_unverified.status_code == 200
        assert client.get(f"/api/v1/twilio/calls/{call_id}").json()["caller_verified"] is False

        # Verify with Student ID
        v_resp = client.post(
            f"/api/v1/twilio/turn/{call_id}",
            data={"SpeechResult": "My student ID is CC2027001"},
        )
        assert v_resp.status_code == 200
        assert client.get(f"/api/v1/twilio/calls/{call_id}").json()["caller_verified"] is True

        # Trigger mock interview over voice
        mi_resp = client.post(
            f"/api/v1/twilio/turn/{call_id}",
            data={"SpeechResult": "Let us do a Java mock interview"},
        )
        assert mi_resp.status_code == 200

        # 2. Unknown caller -> general guidance, then silence x2 -> callback offered & hangup
        inb_unk = client.post(
            "/api/v1/twilio/inbound",
            data={"CallSid": "CA_IN_UNK", "From": "+919999999999", "To": "+15550009999"},
        )
        assert inb_unk.status_code == 200
        unk_call = [c for c in client.get("/api/v1/twilio/calls").json() if c["twilio_call_sid"] == "CA_IN_UNK"][0]
        unk_id = unk_call["call_id"]

        s1 = client.post(f"/api/v1/twilio/silence/{unk_id}")
        assert s1.status_code == 200
        assert "<Gather" in s1.text

        s2 = client.post(f"/api/v1/twilio/silence/{unk_id}")
        assert s2.status_code == 200
        assert "<Hangup" in s2.text
        unk_after = client.get(f"/api/v1/twilio/calls/{unk_id}").json()
        assert unk_after["callback_requested"] is True
        assert memory.get(unk_id) is None
