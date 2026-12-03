"""Phase 2 test suite: Gemini service resilience, FAQ retrieval, Career Guidance, Mock Interviews, and Memory."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import create_app
from app.services.gemini_service import GeminiResult, GeminiService, get_gemini_service
from app.services.memory_service import ConversationMemoryManager, get_memory_manager


class FakeGeminiService:
    """Deterministic async mock replacing GeminiService in API integration tests."""

    def __init__(self, fail_mode: str | None = None, repeat_first_question: bool = False) -> None:
        self.fail_mode = fail_mode
        self.repeat_first_question = repeat_first_question
        self.calls: list[dict] = []
        self._question_counter = 0

    @property
    def is_configured(self) -> bool:
        return self.fail_mode is None

    @property
    def model_name(self) -> str:
        return "gemini-2.5-flash-mock"

    async def generate_text(self, *, system_instruction: str, prompt: str, history=None, temperature: float = 0.4, response_mime_type=None):
        self.calls.append({"type": "text", "system": system_instruction, "prompt": prompt, "history": history or []})
        if self.fail_mode:
            return GeminiResult(ok=False, model=self.model_name, error_code=self.fail_mode, error_message="Mocked failure")
        return GeminiResult(
            ok=True,
            model=self.model_name,
            text="Mocked Gemini grounded response citing database records.",
        )

    async def generate_json(self, *, system_instruction: str, prompt: str, history=None, temperature: float = 0.3):
        self.calls.append({"type": "json", "system": system_instruction, "prompt": prompt, "history": history or []})
        if self.fail_mode:
            return GeminiResult(ok=False, model=self.model_name, error_code=self.fail_mode, error_message="Mocked failure")

        if "Interview Question:" in prompt:
            return GeminiResult(
                ok=True,
                model=self.model_name,
                parsed_json={
                    "technical_knowledge_score": 8.5,
                    "communication_score": 8.0,
                    "answer_quality_score": 8.2,
                    "feedback": "Clear explanation covering core concepts.",
                    "improvement_tip": "Add time complexity trade-offs.",
                },
            )
        if "Q&A History:" in prompt:
            return GeminiResult(
                ok=True,
                model=self.model_name,
                parsed_json={
                    "final_summary": "Strong overall technical foundation with clear communication.",
                    "improvement_suggestions": [
                        "Include complexity bounds in every answer.",
                        "Provide concrete production examples.",
                        "Practise concurrency edge cases.",
                    ],
                },
            )

        self._question_counter += 1
        if self.repeat_first_question and self._question_counter == 2:
            # Deliberately return identical Q1 to verify anti-repeat logic switches to an unasked question
            q_text = "Mock Q1: Explain Java HashMap internals and hash collisions."
        else:
            q_text = f"Mock Q{self._question_counter}: Explain Java HashMap internals and hash collisions." if self._question_counter == 1 else f"Mock Q{self._question_counter}: How does Spring Boot dependency injection work?"
        return GeminiResult(ok=True, model=self.model_name, parsed_json={"question": q_text})


def _build_test_client(tmp_path: Path, fake_gemini: FakeGeminiService):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "test_phase2.db"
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

    memory = ConversationMemoryManager()
    app = create_app(seed_on_startup=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_gemini_service] = lambda: fake_gemini
    app.dependency_overrides[get_memory_manager] = lambda: memory

    return TestClient(app), memory


# --- Unit tests for GeminiService error handling ---

async def test_gemini_service_missing_key_and_error_handling():
    svc = GeminiService(Settings(gemini_api_key=""))
    assert svc.is_configured is False
    res = await svc.generate_text(system_instruction="sys", prompt="hi")
    assert res.ok is False
    assert res.error_code == "missing_api_key"

    # Simulate rate-limit & secret redaction
    secret = "SUPER_SECRET_TEST_KEY_123"
    svc_rl = GeminiService(Settings(gemini_api_key=secret, gemini_max_retries=0))
    svc_rl._client = SimpleNamespace(
        aio=SimpleNamespace(
            models=SimpleNamespace(
                generate_content=AsyncMock(side_effect=RuntimeError(f"429 RESOURCE_EXHAUSTED for {secret}"))
            )
        )
    )
    res_rl = await svc_rl.generate_text(system_instruction="sys", prompt="hi")
    assert res_rl.ok is False
    assert res_rl.error_code == "rate_limited"
    assert secret not in (res_rl.error_message or "")

    # Simulate timeout
    async def slow_call(*_args, **_kwargs):
        await asyncio.sleep(0.2)

    svc_to = GeminiService(Settings(gemini_api_key=secret, gemini_timeout_seconds=0.05, gemini_max_retries=0))
    svc_to._client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=slow_call))
    )
    res_to = await svc_to.generate_text(system_instruction="sys", prompt="hi")
    assert res_to.ok is False
    assert res_to.error_code == "timeout"

    # Simulate fenced JSON parsing
    svc_ok = GeminiService(Settings(gemini_api_key=secret))
    svc_ok._client = SimpleNamespace(
        aio=SimpleNamespace(
            models=SimpleNamespace(
                generate_content=AsyncMock(
                    return_value=SimpleNamespace(text='```json\n{"question": "Explain OOP."}\n```')
                )
            )
        )
    )
    res_json = await svc_ok.generate_json(system_instruction="sys", prompt="ask")
    assert res_json.ok is True
    assert res_json.parsed_json == {"question": "Explain OOP."}


# --- Integration tests for FAQs, Career Guidance, Memory & Mock Interviews ---

def test_faq_listing_and_grounded_query(tmp_path: Path):
    fake_gemini = FakeGeminiService()
    client, _ = _build_test_client(tmp_path, fake_gemini)

    with client:
        list_resp = client.get("/api/v1/faqs")
        assert list_resp.status_code == 200
        assert list_resp.json()["total"] >= 6

        q_resp = client.post(
            "/api/v1/faqs/query",
            json={"query": "When are the upcoming coding assessment dates and schedules?", "language": "English"},
        )
        assert q_resp.status_code == 200
        body = q_resp.json()
        assert len(body["matched_faqs"]) >= 1
        assert len(body["upcoming_drives"]) >= 1
        assert body["ai_provider_status"].startswith("gemini:")


def test_career_guidance_db_grounding_memory_and_fallback(tmp_path: Path):
    fake_gemini = FakeGeminiService()
    client, memory = _build_test_client(tmp_path, fake_gemini)

    with client:
        # Roadmaps endpoint
        rm_resp = client.get("/api/v1/career-guidance/roadmaps", params={"track": "ai_ml"})
        assert rm_resp.status_code == 200
        assert "ai_ml" in rm_resp.json()["roadmaps"]

        # Personalized guidance for student CC2027001
        r1 = client.post(
            "/api/v1/career-guidance/ask",
            json={"student_id": "CC2027001", "question": "Which companies am I eligible for and how should I prepare for Java roles?"},
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["student_id"] == "CC2027001"
        assert d1["recommended_roadmap"]["track"] == "java"
        assert len(d1["eligible_placements"]) > 0
        assert len(d1["retrieved_faqs"]) > 0
        sid = d1["session_id"]

        # Follow-up in same session verifies history is preserved
        r2 = client.post(
            "/api/v1/career-guidance/ask",
            json={"student_id": "CC2027001", "session_id": sid, "question": "What projects should I build next?"},
        )
        assert r2.status_code == 200
        assert len(fake_gemini.calls[-1]["history"]) == 2

        # Clear session memory
        del_resp = client.delete(f"/api/v1/career-guidance/sessions/{sid}")
        assert del_resp.status_code == 200
        assert del_resp.json()["cleared"] is True
        assert client.delete(f"/api/v1/career-guidance/sessions/{sid}").status_code == 404
        assert memory.active_session_count() == 0

        # Unknown student returns 404
        missing = client.post("/api/v1/career-guidance/ask", json={"student_id": "NOPE999", "question": "Help me"})
        assert missing.status_code == 404

    # Fallback mode when Gemini fails (e.g., rate_limited)
    fallback_client, _ = _build_test_client(tmp_path / "fb", FakeGeminiService(fail_mode="rate_limited"))
    with fallback_client:
        fb_resp = fallback_client.post(
            "/api/v1/career-guidance/ask",
            json={"branch": "CSE", "cgpa": 8.5, "preferred_role": "Data Analyst", "question": "Give me a roadmap"},
        )
        assert fb_resp.status_code == 200
        fb_data = fb_resp.json()
        assert fb_data["ai_provider_status"] == "fallback:rate_limited"
        assert fb_data["recommended_roadmap"]["track"] == "data_analytics"
        assert len(fb_data["eligible_placements"]) > 0


def test_mock_interview_lifecycle_non_repeat_and_memory_cleanup(tmp_path: Path):
    fake_gemini = FakeGeminiService(repeat_first_question=True)
    client, memory = _build_test_client(tmp_path, fake_gemini)

    with client:
        # Start two isolated sessions
        s1_resp = client.post(
            "/api/v1/mock-interviews/start",
            json={"student_id": "CC2027001", "job_role": "Java Developer", "max_questions": 2},
        )
        assert s1_resp.status_code == 201
        s1 = s1_resp.json()
        sid1 = s1["session_id"]
        q1 = s1["current_question"]
        assert s1["questions_asked"] == 1
        assert s1["status"] == "in_progress"

        s2_resp = client.post(
            "/api/v1/mock-interviews/start",
            json={"job_role": "Python Developer", "max_questions": 2},
        )
        assert s2_resp.status_code == 201
        sid2 = s2_resp.json()["session_id"]
        assert sid1 != sid2
        assert memory.active_session_count() == 2

        # Submit Answer 1 -> Q2 must NOT repeat Q1 even though fake_gemini tried to repeat it
        a1_resp = client.post(
            f"/api/v1/mock-interviews/{sid1}/answer",
            json={"answer": "HashMap uses buckets and nodes with equals/hashCode, while ConcurrentHashMap supports thread-safe concurrent access."},
        )
        assert a1_resp.status_code == 200
        a1 = a1_resp.json()
        assert a1["questions_answered"] == 1
        assert a1["ready_to_finish"] is False
        assert a1["next_question"] is not None
        assert a1["next_question"] != q1
        assert a1["evaluated_turn"]["technical_knowledge_score"] == 8.5

        # Submit Answer 2 -> reaches max_questions
        a2_resp = client.post(
            f"/api/v1/mock-interviews/{sid1}/answer",
            json={"answer": "Constructor injection ensures required dependencies are immutable and easy to unit test."},
        )
        assert a2_resp.status_code == 200
        a2 = a2_resp.json()
        assert a2["questions_answered"] == 2
        assert a2["ready_to_finish"] is True
        assert a2["next_question"] is None

        # Get interview state before ending
        get_resp = client.get(f"/api/v1/mock-interviews/{sid1}")
        assert get_resp.status_code == 200
        assert len(get_resp.json()["qa_history"]) == 2

        # End interview -> computes averages, summary, and clears sid1 memory (keeping sid2 intact)
        end_resp = client.post(f"/api/v1/mock-interviews/{sid1}/end")
        assert end_resp.status_code == 200
        ended = end_resp.json()
        assert ended["status"] == "completed"
        assert ended["overall_score"] == 8.2
        assert ended["final_summary"]
        assert len(ended["improvement_suggestions"]) >= 1
        assert memory.get(sid1) is None
        assert memory.get(sid2) is not None

        # Answering after end returns 400
        late_ans = client.post(f"/api/v1/mock-interviews/{sid1}/answer", json={"answer": "Extra answer"})
        assert late_ans.status_code == 400
