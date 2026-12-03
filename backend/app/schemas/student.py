"""Pydantic schemas for Student Management (Module 1)."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

AllowedLanguage = Literal["English", "Hindi", "Hinglish"]
AllowedPrepStatus = Literal["Ready", "In Progress", "Needs Support", "Placed"]


class StudentBase(BaseModel):
    """Shared student attributes."""

    student_id: str = Field(..., min_length=3, max_length=32, examples=["CC2027001"])
    full_name: str = Field(..., min_length=2, max_length=120, examples=["Aarav Sharma"])
    phone_number: str = Field(..., min_length=8, max_length=20, examples=["+919000000101"])
    email: EmailStr = Field(..., examples=["aarav.sharma@demo.careerconnect.edu"])
    branch: str = Field(..., min_length=2, max_length=50, examples=["CSE"])
    graduation_year: int = Field(..., ge=2020, le=2035, examples=[2027])
    cgpa: float = Field(..., ge=0.0, le=10.0, examples=[8.6])
    backlog_count: int = Field(default=0, ge=0, le=20)
    has_active_backlog: bool = Field(default=False)
    technical_skills: List[str] = Field(default_factory=list)
    preferred_job_role: str = Field(..., min_length=2, max_length=100, examples=["Java Developer"])
    placement_prep_status: AllowedPrepStatus = Field(default="In Progress")
    preferred_language: AllowedLanguage = Field(default="English")
    call_consent: bool = Field(default=True)
    is_demo_data: bool = Field(default=True)

    @field_validator("branch")
    @classmethod
    def normalize_branch(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        cleaned = value.strip().replace(" ", "").replace("-", "")
        if not cleaned.startswith("+") and cleaned.isdigit():
            cleaned = f"+{cleaned}"
        return cleaned

    @field_validator("technical_skills")
    @classmethod
    def clean_skills(cls, value: List[str]) -> List[str]:
        return [skill.strip() for skill in value if skill and skill.strip()]

    @model_validator(mode="after")
    def sync_backlog_flags(self) -> "StudentBase":
        if self.backlog_count > 0:
            self.has_active_backlog = True
        elif self.has_active_backlog and self.backlog_count == 0:
            self.backlog_count = 1
        return self


class StudentCreate(StudentBase):
    """Payload to create a new student."""


class StudentUpdate(BaseModel):
    """Partial update payload for an existing student."""

    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    phone_number: Optional[str] = Field(default=None, min_length=8, max_length=20)
    email: Optional[EmailStr] = None
    branch: Optional[str] = Field(default=None, min_length=2, max_length=50)
    graduation_year: Optional[int] = Field(default=None, ge=2020, le=2035)
    cgpa: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    backlog_count: Optional[int] = Field(default=None, ge=0, le=20)
    has_active_backlog: Optional[bool] = None
    technical_skills: Optional[List[str]] = None
    preferred_job_role: Optional[str] = Field(default=None, min_length=2, max_length=100)
    placement_prep_status: Optional[AllowedPrepStatus] = None
    preferred_language: Optional[AllowedLanguage] = None
    call_consent: Optional[bool] = None

    @field_validator("branch")
    @classmethod
    def normalize_branch(cls, value: Optional[str]) -> Optional[str]:
        return value.strip().upper() if value is not None else None

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().replace(" ", "").replace("-", "")
        if not cleaned.startswith("+") and cleaned.isdigit():
            cleaned = f"+{cleaned}"
        return cleaned

    @field_validator("technical_skills")
    @classmethod
    def clean_skills(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        return [skill.strip() for skill in value if skill and skill.strip()]


class StudentOut(StudentBase):
    """Student response representation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    backlog_status: str
    created_at: datetime
    updated_at: datetime


class StudentListResponse(BaseModel):
    """Paginated student list response."""

    total: int
    skip: int
    limit: int
    items: List[StudentOut]


class StudentCsvImportResponse(BaseModel):
    """Summary returned after importing students from CSV."""

    created: int
    updated: int
    skipped: int
    errors: List[str] = Field(default_factory=list)
