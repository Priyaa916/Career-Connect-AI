"""Mock Interview Session ORM model for Module 4 (AI Mock Interview)."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MockInterviewSession(Base):
    """Persists a student's mock interview session, Q&A turns, scores, and feedback."""

    __tablename__ = "mock_interview_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    session_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    student_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True, index=True
    )
    job_role: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(String(32), default="Intermediate", nullable=False)
    language: Mapped[str] = mapped_column(String(20), default="English", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="in_progress", index=True, nullable=False)
    max_questions: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    questions_asked: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_question: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # List of {"question_number", "question", "answer", "technical_knowledge_score",
    #          "communication_score", "answer_quality_score", "feedback", "improvement_tip"}
    qa_history: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    technical_knowledge_avg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    communication_avg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    answer_quality_avg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    overall_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    final_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    improvement_suggestions: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
