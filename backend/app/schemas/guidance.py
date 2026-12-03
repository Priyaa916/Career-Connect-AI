"""Pydantic schemas for Career Guidance (Module 3) and FAQ Retrieval."""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

AllowedLanguage = Literal["English", "Hindi", "Hinglish"]


class CareerGuidanceRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    student_id: Optional[str] = Field(default=None, examples=["CC2027001"])
    branch: Optional[str] = Field(default=None, examples=["CSE"])
    cgpa: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    skills: Optional[List[str]] = None
    interests: Optional[List[str]] = None
    preferred_role: Optional[str] = Field(default=None, examples=["Java Developer"])
    language: Optional[AllowedLanguage] = None
    session_id: Optional[str] = None


class CareerGuidanceResponse(BaseModel):
    session_id: str
    student_id: Optional[str] = None
    language: str
    intent: str = "career_guidance"
    advice: str
    recommended_roadmap: Dict[str, Any]
    recommended_skills_to_learn: List[str]
    recommended_projects: List[str]
    eligible_placements: List[Dict[str, Any]]
    retrieved_faqs: List[Dict[str, Any]]
    ai_provider_status: str


class FaqQueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    category: Optional[str] = None
    language: AllowedLanguage = Field(default="English")


class FaqQueryResponse(BaseModel):
    query: str
    language: str
    answer: str
    matched_faqs: List[Dict[str, Any]]
    upcoming_drives: List[Dict[str, Any]]
    ai_provider_status: str
