"""Pydantic schemas for Outbound Campaign Management (Module 6)."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

CampaignPurpose = Literal[
    "placement_notification",
    "assessment_reminder",
    "interview_reminder",
    "general_checkin",
]


class CampaignPreviewRequest(BaseModel):
    drive_code: Optional[str] = Field(default=None, examples=["DRV-2027-001"])
    student_ids: Optional[List[str]] = None
    include_ineligible: bool = Field(default=False)


class CampaignPreviewStudentOut(BaseModel):
    student_id: str
    full_name: str
    phone_number: str
    branch: str
    cgpa: float
    preferred_language: str
    call_consent: bool
    eligible: bool
    reasons: List[str] = Field(default_factory=list)


class CampaignPreviewResponse(BaseModel):
    drive_code: Optional[str] = None
    total_evaluated: int
    selected_count: int
    excluded_count: int
    selected: List[CampaignPreviewStudentOut]
    excluded: List[CampaignPreviewStudentOut]


class CampaignCreateRequest(BaseModel):
    name: str = Field(..., min_length=3, max_length=160, examples=["ApexNova Drive Reminder"])
    drive_code: Optional[str] = Field(default=None, examples=["DRV-2027-001"])
    purpose: CampaignPurpose = Field(default="placement_notification")
    student_ids: Optional[List[str]] = None
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    custom_message: Optional[str] = Field(default=None, max_length=600)
    max_concurrency: Optional[int] = Field(default=None, ge=1, le=50)
    rate_limit_per_minute: Optional[int] = Field(default=None, ge=1, le=600)
    max_retries: Optional[int] = Field(default=None, ge=0, le=10)
    scheduled_at: Optional[datetime] = None


class CampaignScheduleRequest(BaseModel):
    scheduled_at: datetime


class CampaignAddStudentsRequest(BaseModel):
    student_ids: List[str] = Field(..., min_length=1)


class CampaignRecipientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    campaign_id: str
    student_id: str
    phone_number: str
    status: str
    retry_count: int
    next_retry_at: Optional[datetime] = None
    last_call_id: Optional[str] = None
    last_error: Optional[str] = None
    retry_history: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    campaign_id: str
    name: str
    drive_code: Optional[str] = None
    purpose: str
    status: str
    idempotency_key: Optional[str] = None
    custom_message: Optional[str] = None
    max_concurrency: int
    rate_limit_per_minute: int
    max_retries: int
    total_recipients: int
    pending_count: int
    in_progress_count: int
    completed_count: int
    failed_count: int
    cancelled_count: int
    skipped_count: int
    created_at: datetime
    scheduled_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class CampaignDetailOut(CampaignOut):
    recipients: List[CampaignRecipientOut] = Field(default_factory=list)
