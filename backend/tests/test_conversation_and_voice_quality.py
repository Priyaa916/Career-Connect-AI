"""Tests for progressive conversation quality, dynamic DB placement queries, and dual-provider TTS."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import create_app
from app.services.gemini_service import GeminiService, get_gemini_service
from app.services.memory_service import ConversationMemoryManager, get_memory_manager
from app.voice.english_tts import EnglishTTSService, get_english_tts_service
from app.voice.sarvam_tts import SarvamTTSResult


class MockedEnglishTTS(EnglishTTSService):
    async def synthesize(self, *, text: str, voice_override=None) -> SarvamTTSResult:
        out_path = self._audio_dir / "mock_us_en.mp3"
        out_path.write_bytes(b"ID3MOCKMP3")
        return SarvamTTSResult(
            ok=True,
            audio_id="mockusen01",
            audio_path=out_path,
            audio_url="/api/v1/voice/audio/mockusen01",
            content_type="audio/mpeg",
            language_code="en-US",
            speaker="en-US-JennyNeural",
            model="edge_tts",
            latency_ms=12.0,
        )


def _make_client(tmp_path: Path):
    db_file = tmp_path / "test_conv.db"
    audio_dir = tmp_path / "audio_cache"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        c = conn.cursor()
        c.execute("PRAGMA foreign_keys=ON")
        c.close()

    SessionLocalTest = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    from app.models import call_log, campaign, mock_interview, placement, student  # noqa: F401

    Base.metadata.create_all(bind=engine)
    with SessionLocalTest() as db:
        seed_database(db)

    app = create_app(seed_on_startup=False)
    memory = ConversationMemoryManager()
    eng_tts = MockedEnglishTTS(settings=Settings(audio_cache_dir=str(audio_dir.as_posix())), audio_dir=audio_dir)

    def override_db():
        db = SessionLocalTest()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_gemini_service] = lambda: GeminiService(Settings(gemini_api_key=""))
    app.dependency_overrides[get_memory_manager] = lambda: memory
    app.dependency_overrides[get_english_tts_service] = lambda: eng_tts
    return TestClient(app), memory


def test_progressive_multi_turn_career_dialogue_no_roadmap_dump(tmp_path: Path):
    client, _ = _make_client(tmp_path)
    with client:
        # Turn 1: Broad question -> asks clarifying question instead of dumping roadmap
        r1 = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "What should I study?", "session_id": "conv-1"},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert "?" in d1["response_text"]
        assert "Campus Placement Portal" not in d1["response_text"]
        assert d1["tts_language_code"] == "en-US"
        assert d1["tts_status"] == "edge_tts:en-US-JennyNeural"

        # Turn 2: Student specifies software development -> asks language preference
        r2 = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "Software development", "session_id": "conv-1"},
        )
        assert r2.status_code == 200
        t2 = r2.json()["response_text"]
        assert "Java" in t2 and "Python" in t2

        # Turn 3: Student specifies Java -> asks OOP/Collections comfort level
        r3 = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "Java", "session_id": "conv-1"},
        )
        assert r3.status_code == 200
        t3 = r3.json()["response_text"]
        assert "OOP" in t3 or "Collections" in t3

        # Turn 4: Student answers level -> gives focused step
        r4 = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "I know OOP and Collections", "session_id": "conv-1"},
        )
        assert r4.status_code == 200
        r4_text = r4.json()["response_text"]
        assert "Spring Boot" in r4_text or "foundation" in r4_text


def test_greetings_and_dynamic_placement_db_retrieval(tmp_path: Path):
    client, memory = _make_client(tmp_path)
    with client:
        # Pure greeting stays natural and is stored in memory
        g = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "Hello", "session_id": "conv-place"},
        )
        assert g.status_code == 200
        assert "ApexNova" not in g.json()["response_text"]
        assert len(memory.get_history_messages("conv-place")) == 2

        # Company list query pulls real DB companies & packages
        c_list = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "Which companies are coming to college?", "session_id": "conv-place"},
        )
        assert c_list.status_code == 200
        resp_text = c_list.json()["response_text"]
        assert "ApexNova Systems" in resp_text or "VortexAI Labs" in resp_text
        assert "LPA" in resp_text

        # Specific company package query
        pkg = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "What is the package for ApexNova Systems?", "session_id": "conv-place"},
        )
        assert pkg.status_code == 200
        assert "11.5 LPA" in pkg.json()["response_text"]

        # Unlisted company -> never invents details
        unk = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "Am I eligible for Google?", "student_id": "CC2027001", "session_id": "conv-place"},
        )
        assert unk.status_code == 200
        assert "not currently listed" in unk.json()["response_text"].lower()

        # Hindi placement query
        hi = client.post(
            "/api/v1/voice/converse-text",
            json={"text": "ApexNova ka package kitna hai?", "language_hint": "Hindi", "session_id": "conv-hi"},
        )
        assert hi.status_code == 200
        assert "11.5 LPA" in hi.json()["response_text"]
        assert hi.json()["detected_language"] == "Hindi"
