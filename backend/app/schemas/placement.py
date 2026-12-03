"""Pydantic schemas for Placement Management (Module 2)."""

from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

PlacementStatus = Literal["Open", "Upcoming", "Closed"]


class PlacementBase(BaseModel):
    """Shared placement opportunity fields."""

    drive_code: str = Field(..., min_length=3, max_length=32, examples=["DRV-2027-001"])
    company_name: str = Field(..., min_length=2, max_length=120, examples=["ApexNova Systems"])
    job_role: str = Field(..., min_length=2, max_length=120, examples=["Associate Java Engineer"])
    eligibility_criteria: str = Field(..., min_length=5)
    min_cgpa: float = Field(..., ge=0.0, le=10.0, examples=[7.0])
    max_backlogs_allowed: int = Field(default=0, ge=0, le=10)
    eligible_branches: List[str] = Field(default_factory=list)
    required_skills: List[str] = Field(default_factory=list)
    salary_package: str = Field(..., min_length=2, max_length=64, examples=["10.5 LPA"])
    job_location: str = Field(..., min_length=2, max_length=100, examples=["Bengaluru"])
    application_deadline: date
    assessment_date: Optional[date] = None
    interview_date: Optional[date] = None
    selection_process: List[str] = Field(default_factory=list)
    status: PlacementStatus = Field(default="Open")
    is_demo_data: bool = Field(default=True)
    data_disclaimer: str = Field(
        default="Fictional demonstration data for CareerConnect AI",
        max_length=255,
    )

    @field_validator("eligible_branches")
    @classmethod
    def normalize_branches(cls, value: List[str]) -> List[str]:
        return [b.strip().upper() for b in value if b and b.strip()]

    @field_validator("required_skills", "selection_process")
    @classmethod
    def clean_list_items(cls, value: List[str]) -> List[str]:
        return [item.strip() for item in value if item and item.strip()]


class PlacementCreate(PlacementBase):
    """Payload to create a placement drive."""


class PlacementUpdate(BaseModel):
    """Partial update payload for a placement drive."""

    company_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    job_role: Optional[str] = Field(default=None, min_length=2, max_length=120)
    eligibility_criteria: Optional[str] = Field(default=None, min_length=5)
    min_cgpa: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    max_backlogs_allowed: Optional[int] = Field(default=None, ge=0, le=10)
    eligible_branches: Optional[List[str]] = None
    required_skills: Optional[List[str]] = None
    salary_package: Optional[str] = Field(default=None, min_length=2, max_length=64)
    job_location: Optional[str] = Field(default=None, min_length=2, max_length=100)
    application_deadline: Optional[date] = None
    assessment_date: Optional[date] = None
    interview_date: Optional[date] = None
    selection_process: Optional[List[str]] = None
    status: Optional[PlacementStatus] = None

    @field_validator("eligible_branches")
    @classmethod
    def normalize_branches(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        return [b.strip().upper() for b in value if b and b.strip()]


class PlacementOut(PlacementBase):
    """Placement drive response representation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class PlacementListResponse(BaseModel):
    """Paginated placement list response."""

    total: int
    skip: int
    limit: int
    items: List[PlacementOut]


class EligibilityMatchOut(BaseModel):
    """Detailed eligibility evaluation for a student against a placement drive."""

    placement: PlacementOut
    is_eligible: bool
    matched_skills: List[str]
    missing_skills: List[str]
    reasons: List[str]
