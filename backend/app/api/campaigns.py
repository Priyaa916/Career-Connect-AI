"""Outbound Campaign Management APIs (Module 6 & Module 10)."""

import csv
import io
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.twilio_voice import get_call_session_service
from app.core.security import require_admin_api_key
from app.database.session import get_db
from app.models.campaign import CampaignRecipient, OutboundCampaign
from app.models.student import Student
from app.schemas.campaign import (
    CampaignAddStudentsRequest,
    CampaignCreateRequest,
    CampaignDetailOut,
    CampaignOut,
    CampaignPreviewRequest,
    CampaignPreviewResponse,
    CampaignScheduleRequest,
)
from app.schemas.student import StudentCreate
from app.services.call_session_service import CallSessionService
from app.workers.campaign_worker import CampaignManager, get_campaign_manager

router = APIRouter(
    prefix="/campaigns",
    tags=["Outbound Campaigns"],
    dependencies=[Depends(require_admin_api_key)],
)


@router.get("/worker-health")
def campaign_worker_health(
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    return manager.get_worker_health(db)


@router.post("/preview-eligible", response_model=CampaignPreviewResponse)
def preview_campaign_students(
    payload: CampaignPreviewRequest,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    return manager.preview_eligible_students(
        db=db,
        drive_code=payload.drive_code,
        student_ids=payload.student_ids,
        include_ineligible=payload.include_ineligible,
    )


@router.post("", response_model=CampaignOut, status_code=status.HTTP_201_CREATED)
def create_campaign(
    payload: CampaignCreateRequest,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    return manager.create_campaign(
        db=db,
        name=payload.name,
        drive_code=payload.drive_code,
        purpose=payload.purpose,
        student_ids=payload.student_ids,
        idempotency_key=payload.idempotency_key,
        custom_message=payload.custom_message,
        max_concurrency=payload.max_concurrency,
        rate_limit_per_minute=payload.rate_limit_per_minute,
        max_retries=payload.max_retries,
        scheduled_at=payload.scheduled_at,
    )


@router.post("/upload-csv", response_model=CampaignOut, status_code=status.HTTP_201_CREATED)
async def create_campaign_from_csv(
    file: UploadFile = File(...),
    name: str = Form(...),
    drive_code: Optional[str] = Form(default=None),
    purpose: str = Form(default="placement_notification"),
    idempotency_key: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a valid .csv file.")

    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text))
    student_ids: List[str] = []

    for row in reader:
        sid = (row.get("student_id") or "").strip()
        if not sid:
            continue
        existing = db.query(Student).filter(Student.student_id == sid).first()
        if not existing:
            raw_skills = row.get("technical_skills") or ""
            delim = "|" if "|" in raw_skills else ","
            skills = [s.strip() for s in raw_skills.split(delim) if s.strip()]
            backlog_count = int(row.get("backlog_count") or 0)
            consent = str(row.get("call_consent", "true")).strip().lower() in {"true", "1", "yes"}
            validated = StudentCreate(
                student_id=sid,
                full_name=(row.get("full_name") or "").strip(),
                phone_number=(row.get("phone_number") or "").strip(),
                email=(row.get("email") or "").strip(),
                branch=(row.get("branch") or "CSE").strip(),
                graduation_year=int(row.get("graduation_year") or 2027),
                cgpa=float(row.get("cgpa") or 7.0),
                backlog_count=backlog_count,
                has_active_backlog=backlog_count > 0,
                technical_skills=skills,
                preferred_job_role=(row.get("preferred_job_role") or "Software Engineer").strip(),
                placement_prep_status=(row.get("placement_prep_status") or "In Progress").strip(),
                preferred_language=(row.get("preferred_language") or "English").strip(),
                call_consent=consent,
            )
            db.add(Student(**validated.model_dump()))
            db.flush()
        student_ids.append(sid)

    db.commit()
    return manager.create_campaign(
        db=db,
        name=name,
        drive_code=drive_code,
        purpose=purpose,
        student_ids=student_ids,
        idempotency_key=idempotency_key,
    )


@router.get("", response_model=List[CampaignOut])
def list_campaigns(
    campaign_status: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(OutboundCampaign)
    if campaign_status:
        query = query.filter(OutboundCampaign.status == campaign_status.strip().lower())
    return query.order_by(OutboundCampaign.created_at.desc()).limit(limit).all()


@router.get("/{campaign_id}", response_model=CampaignDetailOut)
def get_campaign_detail(
    campaign_id: str,
    recipient_status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    campaign = (
        db.query(OutboundCampaign)
        .filter(OutboundCampaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")

    rec_query = db.query(CampaignRecipient).filter(CampaignRecipient.campaign_id == campaign_id)
    if recipient_status:
        rec_query = rec_query.filter(CampaignRecipient.status == recipient_status.strip().lower())
    recipients = rec_query.order_by(CampaignRecipient.id.asc()).all()

    out = CampaignDetailOut.model_validate(campaign)
    out.recipients = recipients
    return out


@router.get("/{campaign_id}/stats")
def get_campaign_stats(campaign_id: str, db: Session = Depends(get_db)):
    campaign = (
        db.query(OutboundCampaign)
        .filter(OutboundCampaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")

    recipients = (
        db.query(CampaignRecipient)
        .filter(CampaignRecipient.campaign_id == campaign_id)
        .all()
    )
    total_retries = sum(r.retry_count for r in recipients)
    processed = campaign.completed_count + campaign.failed_count + campaign.cancelled_count + campaign.skipped_count
    progress_pct = round((processed / campaign.total_recipients) * 100.0, 1) if campaign.total_recipients else 0.0

    return {
        "campaign_id": campaign.campaign_id,
        "name": campaign.name,
        "status": campaign.status,
        "total_recipients": campaign.total_recipients,
        "pending_count": campaign.pending_count,
        "in_progress_count": campaign.in_progress_count,
        "completed_count": campaign.completed_count,
        "failed_count": campaign.failed_count,
        "cancelled_count": campaign.cancelled_count,
        "skipped_count": campaign.skipped_count,
        "total_retries": total_retries,
        "progress_percent": progress_pct,
    }


@router.get("/{campaign_id}/retries")
def get_campaign_retries(campaign_id: str, db: Session = Depends(get_db)):
    campaign = (
        db.query(OutboundCampaign)
        .filter(OutboundCampaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")

    recipients = (
        db.query(CampaignRecipient)
        .filter(CampaignRecipient.campaign_id == campaign_id)
        .order_by(CampaignRecipient.id.asc())
        .all()
    )
    items = [
        {
            "recipient_id": r.id,
            "student_id": r.student_id,
            "status": r.status,
            "retry_count": r.retry_count,
            "last_call_id": r.last_call_id,
            "last_error": r.last_error,
            "retry_history": r.retry_history or [],
        }
        for r in recipients
        if r.retry_count > 0 or (r.retry_history and len(r.retry_history) > 0) or r.last_error
    ]
    return {"campaign_id": campaign_id, "total_with_retries_or_errors": len(items), "items": items}


@router.post("/{campaign_id}/students")
def add_campaign_students(
    campaign_id: str,
    payload: CampaignAddStudentsRequest,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    return manager.add_students_to_campaign(
        db=db,
        campaign_id=campaign_id,
        student_ids=payload.student_ids,
    )


@router.post("/{campaign_id}/start", response_model=CampaignOut)
async def start_campaign(
    campaign_id: str,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    return manager.start_campaign(
        db=db,
        campaign_id=campaign_id,
        call_service_factory=lambda: call_service,
        run_in_background=True,
    )


@router.post("/{campaign_id}/pause", response_model=CampaignOut)
def pause_campaign(
    campaign_id: str,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    return manager.pause_campaign(db=db, campaign_id=campaign_id)


@router.post("/{campaign_id}/resume", response_model=CampaignOut)
async def resume_campaign(
    campaign_id: str,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
    call_service: CallSessionService = Depends(get_call_session_service),
):
    return manager.resume_campaign(
        db=db,
        campaign_id=campaign_id,
        call_service_factory=lambda: call_service,
    )


@router.post("/{campaign_id}/cancel", response_model=CampaignOut)
def cancel_campaign(
    campaign_id: str,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    return manager.cancel_campaign(db=db, campaign_id=campaign_id)


@router.post("/{campaign_id}/schedule", response_model=CampaignOut)
def schedule_campaign(
    campaign_id: str,
    payload: CampaignScheduleRequest,
    db: Session = Depends(get_db),
    manager: CampaignManager = Depends(get_campaign_manager),
):
    return manager.schedule_campaign(
        db=db,
        campaign_id=campaign_id,
        scheduled_at=payload.scheduled_at,
    )
