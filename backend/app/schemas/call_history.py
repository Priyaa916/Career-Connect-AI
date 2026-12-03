"""Pydantic schemas for Call History and Traceability (Module 8)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class CallHistoryItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    call_id: str
    twilio_call_sid: Optional[str] = None
    student_id: Optional[str] = None
    drive_code: Optional[str] = None
    campaign_id: Optional[str] = None
    campaign_item_id: Optional[int] = None
    call_type: str
    purpose: str
    phone_number: str
    caller_verified: bool
    callback_requested: bool
    language_used: str
    status: str
    outcome: str
    transcript: List[Dict[str, Any]] = Field(default_factory=list)
    stage_timestamps: Dict[str, Any] = Field(default_factory=dict)
    stt_latency_ms: Optional[float] = None
    gemini_latency_ms: Optional[float] = None
    tts_latency_ms: Optional[float] = None
    ai_latency_ms: Optional[float] = None
    total_processing_ms: Optional[float] = None
    duration_seconds: Optional[int] = None
    retry_count: int
    silence_count: int
    error_details: Optional[str] = None
    started_at: datetime
    ended_at: Optional[datetime] = None


class CallHistoryListResponse(BaseModel):
    total: int
    skip: int
    limit: int
    items: List[CallHistoryItemOut]


class CallTranscriptOut(BaseModel):
    call_id: str
    twilio_call_sid: Optional[str] = None
    student_id: Optional[str] = None
    phone_number: str
    call_type: str
    language_used: str
    outcome: str
    transcript: List[Dict[str, Any]] = Field(default_factory=list)


class CallSummaryOut(BaseModel):
    total_calls: int
    inbound_calls: int
    outbound_calls: int
    successful_calls: int
    failed_calls: int
    callback_requested_calls: int
    avg_stt_latency_ms: Optional[float] = None
    avg_gemini_latency_ms: Optional[float] = None
    avg_tts_latency_ms: Optional[float] = None
    avg_total_processing_ms: Optional[float] = None
