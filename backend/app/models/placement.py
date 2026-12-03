"""Placement Drive ORM model for Module 2 (Placement Management)."""

from datetime import date, datetime, timezone
from typing import List, Optional

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Placement(Base):
    """Represents a fictional campus placement opportunity."""

    __tablename__ = "placements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    drive_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    company_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    job_role: Mapped[str] = mapped_column(String(120), nullable=False)
    eligibility_criteria: Mapped[str] = mapped_column(Text, nullable=False)
    min_cgpa: Mapped[float] = mapped_column(Float, nullable=False)
    max_backlogs_allowed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    eligible_branches: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    required_skills: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    salary_package: Mapped[str] = mapped_column(String(64), nullable=False)
    job_location: Mapped[str] = mapped_column(String(100), nullable=False)
    application_deadline: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    assessment_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    interview_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    selection_process: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="Open", index=True, nullable=False)
    is_demo_data: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_disclaimer: Mapped[str] = mapped_column(
        String(255),
        default="Fictional demonstration data for CareerConnect AI",
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
