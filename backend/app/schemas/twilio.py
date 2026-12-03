"""Pydantic schemas for Twilio Programmable Voice (Inbound, Outbound, Call Logs)."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

OutboundPurpose = Literal[
    "placement_notification",
    "assessment_reminder",
    "interview_reminder",
    "general_checkin",
]


class OutboundCallRequest(BaseModel):
    student_id: str = Field(..., min_length=3, max_length=32, examples=["CC2027001"])
    drive_code: Optional[str] = Field(default=None, examples=["DRV-2027-001"])
    purpose: OutboundPurpose = Field(default="placement_notification")
    custom_message: Optional[str] = Field(default=None, max_length=600)


class OutboundCallResponse(BaseModel):
    ok: bool
    call_id: str
    twilio_call_sid: Optional[str] = None
    student_id: str
    drive_code: Optional[str] = None
    phone_number: str
    status: str
    twiml_url: str
    error_code: Optional[str] = None
    error_message: Optional[str] = None


class CallTranscriptTurn(BaseModel):
    speaker: str
    text: str
    language: str
    timestamp: str


class CallLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    call_id: str
    twilio_call_sid: Optional[str] = None
    student_id: Optional[str] = None
    drive_code: Optional[str] = None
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
    ai_latency_ms: Optional[float] = None
    duration_seconds: Optional[int] = None
    retry_count: int
    silence_count: int
    error_details: Optional[str] = None
    started_at: datetime
    ended_at: Optional[datetime] = None
