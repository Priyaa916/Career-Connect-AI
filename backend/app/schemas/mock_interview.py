"""Pydantic schemas for AI Mock Interview Engine (Module 4)."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

AllowedLanguage = Literal["English", "Hindi", "Hinglish"]
AllowedDifficulty = Literal["Beginner", "Intermediate", "Advanced"]


class MockInterviewStartRequest(BaseModel):
    job_role: str = Field(..., min_length=2, max_length=100, examples=["Java Developer"])
    student_id: Optional[str] = Field(default=None, examples=["CC2027001"])
    difficulty: AllowedDifficulty = Field(default="Intermediate")
    language: Optional[AllowedLanguage] = None
    max_questions: int = Field(default=5, ge=1, le=10)


class InterviewTurnOut(BaseModel):
    question_number: int
    question: str
    answer: str
    technical_knowledge_score: float
    communication_score: float
    answer_quality_score: float
    feedback: str
    improvement_tip: str


class MockInterviewSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: str
    student_id: Optional[str] = None
    job_role: str
    difficulty: str
    language: str
    status: str
    max_questions: int
    questions_asked: int
    current_question: Optional[str] = None
    qa_history: List[InterviewTurnOut] = Field(default_factory=list)
    technical_knowledge_avg: Optional[float] = None
    communication_avg: Optional[float] = None
    answer_quality_avg: Optional[float] = None
    overall_score: Optional[float] = None
    final_summary: Optional[str] = None
    improvement_suggestions: List[str] = Field(default_factory=list)
    started_at: datetime
    ended_at: Optional[datetime] = None


class MockInterviewAnswerRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=4000)


class MockInterviewAnswerResponse(BaseModel):
    session_id: str
    status: str
    evaluated_turn: InterviewTurnOut
    next_question: Optional[str] = None
    questions_answered: int
    max_questions: int
    ready_to_finish: bool
    ai_provider_status: str
