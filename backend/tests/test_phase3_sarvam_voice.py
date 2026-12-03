"""Phase 3 test suite: Sarvam AI STT, TTS, language detection, and bilingual voice pipeline."""

import base64
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import create_app
from app.services.gemini_service import GeminiResult, get_gemini_service
from app.services.memory_service import ConversationMemoryManager, get_memory_manager
from app.voice.language import detect_language
from app.voice.sarvam_stt import SarvamSTTService, get_sarvam_stt_service
from app.voice.sarvam_tts import SarvamTTSService, get_sarvam_tts_service

SAMPLE_WAV_BYTES = b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"


class FakeGeminiForVoice:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    @property
    def is_configured(self) -> bool:
        return True

    @property
    def model_name(self) -> str:
        return "gemini-2.5-flash-mock"

    async def generate_text(self, *, system_instruction: str, prompt: str, history=None, temperature: float = 0.4, response_mime_type=None):
        self.calls.append({"system": system_instruction, "prompt": prompt, "history": history or []})
        if "Reply in Hindi" in system_instruction:
            return GeminiResult(ok=True, model=self.model_name, text="आपके CGPA और branch के आधार पर ApexNova Systems के लिए आप eligible हैं।")
        if "Reply in Hinglish" in system_instruction:
            return GeminiResult(ok=True, model=self.model_name, text="Aap ApexNova Systems aur CloudCraft Digital ke liye eligible hain.")
        return GeminiResult(ok=True, model=self.model_name, text="You are eligible for ApexNova Systems. Focus on Java and DSA.")


def _build_voice_client(tmp_path: Path, stt_handler, tts_handler):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "test_phase3.db"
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

    from app.models import mock_interview, placement, student  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_database(db)

    settings = Settings(
        sarvam_api_key="SARVAM_TEST_SECRET_KEY",
        sarvam_stt_model="saaras:v4",
        sarvam_tts_model="bulbul:v3",
        sarvam_tts_speaker_en="kavya",
        sarvam_tts_speaker_hi="shubh",
        sarvam_max_retries=0,
        audio_cache_dir=str(audio_dir.as_posix()),
    )

    stt_client = httpx.AsyncClient(transport=httpx.MockTransport(stt_handler))
    tts_client = httpx.AsyncClient(transport=httpx.MockTransport(tts_handler))

    stt_service = SarvamSTTService(settings=settings, http_client=stt_client)
    tts_service = SarvamTTSService(settings=settings, http_client=tts_client, audio_dir=audio_dir)
    fake_gemini = FakeGeminiForVoice()
    memory = ConversationMemoryManager()

    app = create_app(seed_on_startup=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_sarvam_stt_service] = lambda: stt_service
    app.dependency_overrides[get_sarvam_tts_service] = lambda: tts_service
    app.dependency_overrides[get_gemini_service] = lambda: fake_gemini
    app.dependency_overrides[get_memory_manager] = lambda: memory

    return TestClient(app), fake_gemini, memory


def test_bilingual_language_detection():
    en = detect_language("Which Java drives am I eligible for?", sarvam_language_code="en-IN")
    assert en.label == "English" and en.bcp47_code == "en-IN"

    hi = detect_language("मेरी प्लेसमेंट पात्रता क्या है", sarvam_language_code="hi-IN")
    assert hi.label == "Hindi" and hi.bcp47_code == "hi-IN"

    hinglish_roman = detect_language("Mujhe Java placement eligibility batao please", sarvam_language_code="en-IN")
    assert hinglish_roman.label == "Hinglish" and hinglish_roman.bcp47_code == "hi-IN"

    hinglish_mixed = detect_language("मेरा Java और SQL interview कब है", sarvam_language_code="hi-IN")
    assert hinglish_mixed.label == "Hinglish" and hinglish_mixed.bcp47_code == "hi-IN"


async def test_sarvam_stt_and_tts_error_resilience(tmp_path: Path):
    # Missing API key
    stt_missing = SarvamSTTService(settings=Settings(sarvam_api_key=""))
    res_stt_missing = await stt_missing.transcribe(audio_bytes=SAMPLE_WAV_BYTES, filename="q.wav")
    assert res_stt_missing.ok is False
    assert res_stt_missing.error_code == "missing_api_key"

    tts_missing = SarvamTTSService(settings=Settings(sarvam_api_key=""), audio_dir=tmp_path / "a1")
    res_tts_missing = await tts_missing.synthesize(text="Hello student")
    assert res_tts_missing.ok is False
    assert res_tts_missing.error_code == "missing_api_key"

    # Rate limit + secret redaction
    secret = "SECRET_SARVAM_999"
    rl_stt_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(429, text=f"Rate limit exceeded for {secret}")
        )
    )
    stt_rl = SarvamSTTService(
        settings=Settings(sarvam_api_key=secret, sarvam_max_retries=0),
        http_client=rl_stt_client,
    )
    res_rl = await stt_rl.transcribe(audio_bytes=SAMPLE_WAV_BYTES, filename="q.wav")
    assert res_rl.ok is False
    assert res_rl.error_code == "rate_limited"
    assert secret not in (res_rl.error_message or "")

    # Timeout handling on TTS
    def raise_timeout(_req):
        raise httpx.ReadTimeout("Timed out")

    to_tts_client = httpx.AsyncClient(transport=httpx.MockTransport(raise_timeout))
    tts_to = SarvamTTSService(
        settings=Settings(sarvam_api_key=secret, sarvam_max_retries=0),
        http_client=to_tts_client,
        audio_dir=tmp_path / "a2",
    )
    res_to = await tts_to.synthesize(text="Hello")
    assert res_to.ok is False
    assert res_to.error_code == "timeout"


def test_voice_stt_tts_health_and_validation_endpoints(tmp_path: Path):
    captured_tts_payloads = []

    def stt_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-subscription-key"] == "SARVAM_TEST_SECRET_KEY"
        return httpx.Response(
            200,
            json={"transcript": "Mujhe Java placement eligibility batao", "language_code": "hi-IN"},
        )

    def tts_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_tts_payloads.append(body)
        encoded = base64.b64encode(SAMPLE_WAV_BYTES).decode("ascii")
        return httpx.Response(200, json={"request_id": "req-1", "audios": [encoded]})

    client, _, _ = _build_voice_client(tmp_path, stt_handler, tts_handler)

    with client:
        # Health check
        h = client.get("/api/v1/voice/health")
        assert h.status_code == 200
        assert h.json()["sarvam_configured"] is True
        assert h.json()["stt_model"] == "saaras:v4"
        assert h.json()["tts_model"] == "bulbul:v3"

        # Empty & invalid audio rejected with 400
        empty_resp = client.post(
            "/api/v1/voice/stt",
            files={"file": ("empty.wav", b"", "audio/wav")},
        )
        assert empty_resp.status_code == 400

        bad_fmt = client.post(
            "/api/v1/voice/stt",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_fmt.status_code == 400

        # Hinglish STT
        stt_resp = client.post(
            "/api/v1/voice/stt",
            files={"file": ("hinglish.wav", SAMPLE_WAV_BYTES, "audio/wav")},
        )
        assert stt_resp.status_code == 200
        stt_data = stt_resp.json()
        assert stt_data["ok"] is True
        assert stt_data["detected_language"] == "Hinglish"
        assert stt_data["tts_language_code"] == "hi-IN"

        # Hindi TTS + audio file retrieval
        tts_resp = client.post(
            "/api/v1/voice/tts",
            json={"text": "नमस्ते, आपका स्वागत है।", "language": "Hindi"},
        )
        assert tts_resp.status_code == 200
        tts_data = tts_resp.json()
        assert tts_data["ok"] is True
        assert tts_data["language_code"] == "hi-IN"
        assert tts_data["speaker"] == "shubh"
        assert captured_tts_payloads[-1]["target_language_code"] == "hi-IN"

        audio_resp = client.get(tts_data["audio_url"])
        assert audio_resp.status_code == 200
        assert audio_resp.headers["content-type"].startswith("audio/wav")
        assert audio_resp.content == SAMPLE_WAV_BYTES

        # Unknown audio ID -> 404
        assert client.get("/api/v1/voice/audio/nonexistent123").status_code == 404


def test_full_voice_converse_pipeline_english_hindi_and_fallbacks(tmp_path: Path):
    mode_state = {"scenario": "english"}

    def stt_handler(_request: httpx.Request) -> httpx.Response:
        scen = mode_state["scenario"]
        if scen == "english":
            return httpx.Response(200, json={"transcript": "Which Java drives am I eligible for?", "language_code": "en-IN"})
        if scen == "hindi":
            return httpx.Response(200, json={"transcript": "मेरी पात्रता क्या है", "language_code": "hi-IN"})
        if scen == "unclear":
            return httpx.Response(200, json={"transcript": "   ", "language_code": "en-IN"})
        return httpx.Response(200, json={"transcript": "Tell me about interview prep", "language_code": "en-IN"})

    def tts_handler(_request: httpx.Request) -> httpx.Response:
        if mode_state["scenario"] == "tts_fail":
            return httpx.Response(503, text="TTS temporarily down")
        encoded = base64.b64encode(SAMPLE_WAV_BYTES).decode("ascii")
        return httpx.Response(200, json={"request_id": "req-2", "audios": [encoded]})

    client, fake_gemini, memory = _build_voice_client(tmp_path, stt_handler, tts_handler)

    with client:
        # 1. English voice turn with student_id & session_id
        r_en = client.post(
            "/api/v1/voice/converse",
            files={"file": ("query.wav", SAMPLE_WAV_BYTES, "audio/wav")},
            data={"student_id": "CC2027001", "session_id": "voice-s1"},
        )
        assert r_en.status_code == 200
        d_en = r_en.json()
        assert d_en["ok"] is True
        assert d_en["detected_language"] == "English"
        assert d_en["audio_url"] is not None
        assert len(d_en["eligible_placements"]) > 0
        assert d_en["timings_ms"]["total_ms"] >= 0

        # 2. Hindi follow-up on same session preserves history
        mode_state["scenario"] = "hindi"
        r_hi = client.post(
            "/api/v1/voice/converse",
            files={"file": ("hindi.wav", SAMPLE_WAV_BYTES, "audio/wav")},
            data={"student_id": "CC2027001", "session_id": "voice-s1"},
        )
        assert r_hi.status_code == 200
        d_hi = r_hi.json()
        assert d_hi["detected_language"] == "Hindi"
        assert d_hi["tts_language_code"] == "hi-IN"
        assert len(fake_gemini.calls[-1]["history"]) == 2
        assert memory.active_session_count() == 1

        # 3. TTS failure returns text fallback without crashing
        mode_state["scenario"] = "tts_fail"
        r_fb = client.post(
            "/api/v1/voice/converse",
            files={"file": ("fb.wav", SAMPLE_WAV_BYTES, "audio/wav")},
            data={"student_id": "CC2027001", "session_id": "voice-s2"},
        )
        assert r_fb.status_code == 200
        d_fb = r_fb.json()
        assert d_fb["ok"] is True
        assert d_fb["audio_url"] is None
        assert d_fb["tts_status"].startswith("fallback_text_only:")
        assert d_fb["response_text"]
        assert memory.active_session_count() == 2

        # 4. Unclear audio skips Gemini & TTS to avoid wasted API calls
        calls_before = len(fake_gemini.calls)
        mode_state["scenario"] = "unclear"
        r_unclear = client.post(
            "/api/v1/voice/converse",
            files={"file": ("noise.wav", SAMPLE_WAV_BYTES, "audio/wav")},
            data={"language_hint": "Hindi"},
        )
        assert r_unclear.status_code == 200
        d_un = r_unclear.json()
        assert d_un["ok"] is False
        assert d_un["error_code"] == "unclear_audio"
        assert d_un["ai_provider_status"] == "skipped"
        assert d_un["tts_status"] == "skipped"
        assert len(fake_gemini.calls) == calls_before
