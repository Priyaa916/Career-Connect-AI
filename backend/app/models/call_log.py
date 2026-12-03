"""CallLog ORM model for tracking inbound & outbound Twilio calls (Modules 6, 7, 8)."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CallLog(Base):
    """Persists inbound and outbound voice call metadata, transcripts, and outcomes."""

    __tablename__ = "call_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    call_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    twilio_call_sid: Mapped[Optional[str]] = mapped_column(String(64), unique=True, index=True, nullable=True)
    student_id: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True, index=True
    )
    drive_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    campaign_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    campaign_item_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    call_type: Mapped[str] = mapped_column(String(20), index=True, nullable=False)  # inbound | outbound
    purpose: Mapped[str] = mapped_column(String(64), default="general", nullable=False)
    phone_number: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    caller_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    callback_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    language_used: Mapped[str] = mapped_column(String(20), default="English", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="initiated", index=True, nullable=False)
    outcome: Mapped[str] = mapped_column(String(64), default="pending", index=True, nullable=False)

    transcript: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    stage_timestamps: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    stt_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    gemini_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tts_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ai_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_processing_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    silence_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
