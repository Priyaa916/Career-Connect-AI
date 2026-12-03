"""API routes for Module 3 (Career Guidance Engine) and session memory management."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.guidance import CareerGuidanceRequest, CareerGuidanceResponse
from app.services.career_guidance_service import CareerGuidanceService
from app.services.faq_service import FaqService, get_faq_service
from app.services.gemini_service import GeminiService, get_gemini_service
from app.services.memory_service import ConversationMemoryManager, get_memory_manager

router = APIRouter(prefix="/career-guidance", tags=["Career Guidance"])


def get_career_guidance_service(
    gemini: GeminiService = Depends(get_gemini_service),
    faq_service: FaqService = Depends(get_faq_service),
    memory: ConversationMemoryManager = Depends(get_memory_manager),
) -> CareerGuidanceService:
    return CareerGuidanceService(gemini=gemini, faq_service=faq_service, memory=memory)


@router.get("/roadmaps")
def list_roadmaps(
    track: Optional[str] = Query(default=None, description="Optional track e.g. java, python, full_stack, ai_ml, data_analytics"),
    service: CareerGuidanceService = Depends(get_career_guidance_service),
):
    return {"roadmaps": service.get_roadmaps(track=track)}


@router.post("/ask", response_model=CareerGuidanceResponse)
async def ask_career_guidance(
    payload: CareerGuidanceRequest,
    db: Session = Depends(get_db),
    service: CareerGuidanceService = Depends(get_career_guidance_service),
):
    return await service.advise(
        db=db,
        question=payload.question,
        student_id=payload.student_id,
        branch=payload.branch,
        cgpa=payload.cgpa,
        skills=payload.skills,
        interests=payload.interests,
        preferred_role=payload.preferred_role,
        language=payload.language,
        session_id=payload.session_id,
    )


@router.delete("/sessions/{session_id}")
def clear_guidance_session(
    session_id: str,
    memory: ConversationMemoryManager = Depends(get_memory_manager),
):
    cleared = memory.clear_session(session_id)
    if not cleared:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Career guidance session '{session_id}' not found or already cleared.",
        )
    return {"session_id": session_id, "cleared": True}
