"""Student ORM model for Module 1 (Student Management)."""

from datetime import datetime, timezone
from typing import List

from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Student(Base):
    """Represents a fictional engineering student record for placement & voice support."""

    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    student_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(150), unique=True, index=True, nullable=False)
    branch: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    graduation_year: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    cgpa: Mapped[float] = mapped_column(Float, nullable=False)
    backlog_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    has_active_backlog: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    technical_skills: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    preferred_job_role: Mapped[str] = mapped_column(String(100), nullable=False)
    placement_prep_status: Mapped[str] = mapped_column(String(50), default="In Progress", nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(20), default="English", nullable=False)
    call_consent: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    @property
    def backlog_status(self) -> str:
        """Human-readable backlog status string."""
        if not self.has_active_backlog and self.backlog_count == 0:
            return "No Active Backlogs"
        return f"{self.backlog_count} Active Backlog(s)"
