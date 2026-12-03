"""API routes for Module 4 (AI Mock Interview Engine)."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.mock_interview import (
    MockInterviewAnswerRequest,
    MockInterviewAnswerResponse,
    MockInterviewSessionOut,
    MockInterviewStartRequest,
)
from app.services.gemini_service import GeminiService, get_gemini_service
from app.services.memory_service import ConversationMemoryManager, get_memory_manager
from app.services.mock_interview_service import MockInterviewService

router = APIRouter(prefix="/mock-interviews", tags=["Mock Interviews"])


def get_mock_interview_service(
    gemini: GeminiService = Depends(get_gemini_service),
    memory: ConversationMemoryManager = Depends(get_memory_manager),
) -> MockInterviewService:
    return MockInterviewService(gemini=gemini, memory=memory)


@router.get("", response_model=List[MockInterviewSessionOut])
def list_mock_interviews(
    student_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    service: MockInterviewService = Depends(get_mock_interview_service),
):
    return service.list_sessions(db=db, student_id=student_id, status_filter=status, limit=limit)


@router.post("/start", response_model=MockInterviewSessionOut, status_code=201)
async def start_mock_interview(
    payload: MockInterviewStartRequest,
    db: Session = Depends(get_db),
    service: MockInterviewService = Depends(get_mock_interview_service),
):
    return await service.start_session(
        db=db,
        job_role=payload.job_role,
        student_id=payload.student_id,
        difficulty=payload.difficulty,
        language=payload.language,
        max_questions=payload.max_questions,
    )


@router.post("/{session_id}/answer", response_model=MockInterviewAnswerResponse)
async def submit_mock_interview_answer(
    session_id: str,
    payload: MockInterviewAnswerRequest,
    db: Session = Depends(get_db),
    service: MockInterviewService = Depends(get_mock_interview_service),
):
    return await service.submit_answer(db=db, session_id=session_id, answer=payload.answer)


@router.get("/{session_id}", response_model=MockInterviewSessionOut)
def get_mock_interview_feedback(
    session_id: str,
    db: Session = Depends(get_db),
    service: MockInterviewService = Depends(get_mock_interview_service),
):
    return service.get_session(db=db, session_id=session_id)


@router.post("/{session_id}/end", response_model=MockInterviewSessionOut)
async def end_mock_interview(
    session_id: str,
    db: Session = Depends(get_db),
    service: MockInterviewService = Depends(get_mock_interview_service),
):
    return await service.end_session(db=db, session_id=session_id)
