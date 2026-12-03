"""Per-session isolated conversation memory manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Dict, List, Optional


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ConversationTurn:
    role: str  # "user" | "assistant"
    content: str
    timestamp: str = field(default_factory=_utcnow_iso)


@dataclass
class SessionMemory:
    """Isolated memory container for a single guidance or interview session."""

    session_id: str
    session_type: str  # "career_guidance" | "mock_interview"
    student_id: Optional[str] = None
    student_context: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    turns: List[ConversationTurn] = field(default_factory=list)
    asked_questions: List[str] = field(default_factory=list)
    conversation_state: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_utcnow_iso)
    updated_at: str = field(default_factory=_utcnow_iso)


class ConversationMemoryManager:
    """Thread-safe in-memory session store isolated per session_id."""

    def __init__(self) -> None:
        self._sessions: Dict[str, SessionMemory] = {}
        self._lock = Lock()

    def get_or_create(
        self,
        *,
        session_id: str,
        session_type: str,
        student_id: Optional[str] = None,
        student_context: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> SessionMemory:
        with self._lock:
            existing = self._sessions.get(session_id)
            if existing is None:
                existing = SessionMemory(
                    session_id=session_id,
                    session_type=session_type,
                    student_id=student_id,
                    student_context=dict(student_context or {}),
                    metadata=dict(metadata or {}),
                )
                self._sessions[session_id] = existing
            else:
                if student_id and not existing.student_id:
                    existing.student_id = student_id
                if student_context:
                    existing.student_context.update(student_context)
                if metadata:
                    existing.metadata.update(metadata)
                existing.updated_at = _utcnow_iso()
            return existing

    def get(self, session_id: str) -> Optional[SessionMemory]:
        with self._lock:
            return self._sessions.get(session_id)

    def append_turn(self, session_id: str, role: str, content: str) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return
            session.turns.append(ConversationTurn(role=role, content=content))
            session.updated_at = _utcnow_iso()

    def record_asked_question(self, session_id: str, question: str) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return
            normalized = question.strip()
            if normalized and normalized not in session.asked_questions:
                session.asked_questions.append(normalized)
                session.updated_at = _utcnow_iso()

    def get_asked_questions(self, session_id: str) -> List[str]:
        with self._lock:
            session = self._sessions.get(session_id)
            return list(session.asked_questions) if session else []

    def get_history_messages(self, session_id: str, max_turns: int = 12) -> List[Dict[str, str]]:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return []
            recent = session.turns[-max_turns:]
            return [{"role": t.role, "content": t.content} for t in recent]

    def update_state(self, session_id: str, **fields: Any) -> Dict[str, Any]:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return {}
            for k, v in fields.items():
                if v is not None:
                    session.conversation_state[k] = v
            session.updated_at = _utcnow_iso()
            return dict(session.conversation_state)

    def get_state(self, session_id: str) -> Dict[str, Any]:
        with self._lock:
            session = self._sessions.get(session_id)
            return dict(session.conversation_state) if session else {}

    def clear_session(self, session_id: str) -> bool:
        """Delete a session's conversation memory when the session ends."""
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def active_session_count(self) -> int:
        with self._lock:
            return len(self._sessions)


_memory_singleton: Optional[ConversationMemoryManager] = None


def get_memory_manager() -> ConversationMemoryManager:
    global _memory_singleton
    if _memory_singleton is None:
        _memory_singleton = ConversationMemoryManager()
    return _memory_singleton
