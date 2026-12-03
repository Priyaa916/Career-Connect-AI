"""Searchable & paginated Call History APIs (Module 8)."""

from datetime import date, datetime, time, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.call_log import CallLog
from app.models.campaign import CampaignRecipient
from app.schemas.call_history import (
    CallHistoryItemOut,
    CallHistoryListResponse,
    CallSummaryOut,
    CallTranscriptOut,
)

router = APIRouter(prefix="/calls", tags=["Call History"])


def _avg_or_none(value) -> Optional[float]:
    return round(float(value), 2) if value is not None else None


@router.get("/summary", response_model=CallSummaryOut)
def get_call_summary(db: Session = Depends(get_db)):
    total = db.query(CallLog).count()
    inbound = db.query(CallLog).filter(CallLog.call_type == "inbound").count()
    outbound = db.query(CallLog).filter(CallLog.call_type == "outbound").count()
    successful = db.query(CallLog).filter(
        or_(CallLog.status == "completed", CallLog.outcome.in_(["successful", "completed"]))
    ).count()
    failed = db.query(CallLog).filter(
        or_(
            CallLog.status.in_(["failed", "busy", "no-answer", "canceled"]),
            CallLog.outcome.like("failed%"),
        )
    ).count()
    callbacks = db.query(CallLog).filter(CallLog.callback_requested.is_(True)).count()

    avg_stt, avg_gemini, avg_tts, avg_total = db.query(
        func.avg(CallLog.stt_latency_ms),
        func.avg(CallLog.gemini_latency_ms),
        func.avg(CallLog.tts_latency_ms),
        func.avg(CallLog.total_processing_ms),
    ).one()

    return CallSummaryOut(
        total_calls=total,
        inbound_calls=inbound,
        outbound_calls=outbound,
        successful_calls=successful,
        failed_calls=failed,
        callback_requested_calls=callbacks,
        avg_stt_latency_ms=_avg_or_none(avg_stt),
        avg_gemini_latency_ms=_avg_or_none(avg_gemini),
        avg_tts_latency_ms=_avg_or_none(avg_tts),
        avg_total_processing_ms=_avg_or_none(avg_total),
    )


@router.get("", response_model=CallHistoryListResponse)
def list_call_history(
    q: Optional[str] = Query(default=None, description="Search by call_id, Twilio SID, student_id, or phone"),
    student_id: Optional[str] = Query(default=None),
    phone_number: Optional[str] = Query(default=None),
    call_type: Optional[str] = Query(default=None),
    call_status: Optional[str] = Query(default=None, alias="status"),
    outcome: Optional[str] = Query(default=None),
    language: Optional[str] = Query(default=None),
    campaign_id: Optional[str] = Query(default=None),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(CallLog)

    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                CallLog.call_id.ilike(pattern),
                CallLog.twilio_call_sid.ilike(pattern),
                CallLog.student_id.ilike(pattern),
                CallLog.phone_number.ilike(pattern),
            )
        )
    if student_id:
        query = query.filter(CallLog.student_id == student_id.strip())
    if phone_number:
        query = query.filter(CallLog.phone_number.ilike(f"%{phone_number.strip()}%"))
    if call_type:
        query = query.filter(CallLog.call_type == call_type.strip().lower())
    if call_status:
        query = query.filter(CallLog.status.ilike(call_status.strip()))
    if outcome:
        query = query.filter(CallLog.outcome.ilike(f"%{outcome.strip()}%"))
    if language:
        query = query.filter(CallLog.language_used.ilike(language.strip()))
    if campaign_id:
        query = query.filter(CallLog.campaign_id == campaign_id.strip())
    if date_from:
        start_dt = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        query = query.filter(CallLog.started_at >= start_dt)
    if date_to:
        end_dt = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        query = query.filter(CallLog.started_at <= end_dt)

    total = query.count()
    items = query.order_by(CallLog.started_at.desc()).offset(skip).limit(limit).all()
    return CallHistoryListResponse(total=total, skip=skip, limit=limit, items=items)


@router.get("/{call_id}", response_model=CallHistoryItemOut)
def get_call_detail(call_id: str, db: Session = Depends(get_db)):
    call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
    if not call_log:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Call '{call_id}' not found.")
    return call_log


@router.get("/{call_id}/transcript", response_model=CallTranscriptOut)
def get_call_transcript(call_id: str, db: Session = Depends(get_db)):
    call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
    if not call_log:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Call '{call_id}' not found.")
    return CallTranscriptOut(
        call_id=call_log.call_id,
        twilio_call_sid=call_log.twilio_call_sid,
        student_id=call_log.student_id,
        phone_number=call_log.phone_number,
        call_type=call_log.call_type,
        language_used=call_log.language_used,
        outcome=call_log.outcome,
        transcript=call_log.transcript or [],
    )


@router.get("/{call_id}/retries")
def get_call_retry_history(call_id: str, db: Session = Depends(get_db)):
    call_log = db.query(CallLog).filter(CallLog.call_id == call_id).first()
    if not call_log:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Call '{call_id}' not found.")

    campaign_history = []
    if call_log.campaign_item_id:
        rec = db.query(CampaignRecipient).filter(CampaignRecipient.id == call_log.campaign_item_id).first()
        if rec:
            campaign_history = rec.retry_history or []

    return {
        "call_id": call_log.call_id,
        "twilio_call_sid": call_log.twilio_call_sid,
        "campaign_id": call_log.campaign_id,
        "retry_count": call_log.retry_count,
        "status": call_log.status,
        "outcome": call_log.outcome,
        "error_details": call_log.error_details,
        "retry_history": campaign_history,
    }
