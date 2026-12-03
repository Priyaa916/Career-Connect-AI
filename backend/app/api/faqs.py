"""API routes for Placement FAQ Knowledge Base Retrieval."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.guidance import FaqQueryRequest, FaqQueryResponse
from app.services.faq_service import FaqService, get_faq_service
from app.services.gemini_service import GeminiService, get_gemini_service

router = APIRouter(prefix="/faqs", tags=["FAQs"])


@router.get("")
def list_faqs(
    category: Optional[str] = Query(default=None),
    faq_service: FaqService = Depends(get_faq_service),
):
    items = faq_service.list_faqs(category=category)
    return {"total": len(items), "items": items}


@router.post("/query", response_model=FaqQueryResponse)
async def query_faqs(
    payload: FaqQueryRequest,
    db: Session = Depends(get_db),
    faq_service: FaqService = Depends(get_faq_service),
    gemini: GeminiService = Depends(get_gemini_service),
):
    return await faq_service.answer_query(
        query=payload.query,
        language=payload.language,
        category=payload.category,
        db=db,
        gemini=gemini,
    )
