"""System health endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models.call_log import CallLog
from app.models.campaign import OutboundCampaign
from app.models.mock_interview import MockInterviewSession
from app.models.placement import Placement
from app.models.student import Student

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("")
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db_status = "healthy"
    student_count = 0
    placement_count = 0
    call_count = 0
    campaign_count = 0
    interview_count = 0
    recent_errors = []

    try:
        db.execute(text("SELECT 1"))
        student_count = db.query(Student).count()
        placement_count = db.query(Placement).count()
        call_count = db.query(CallLog).count()
        campaign_count = db.query(OutboundCampaign).count()
        interview_count = db.query(MockInterviewSession).count()
        err_rows = (
            db.query(CallLog)
            .filter(CallLog.error_details.isnot(None))
            .order_by(CallLog.started_at.desc())
            .limit(5)
            .all()
        )
        recent_errors = [
            {
                "call_id": r.call_id,
                "status": r.status,
                "error_details": r.error_details,
                "started_at": r.started_at.isoformat(),
            }
            for r in err_rows
        ]
    except Exception as exc:  # noqa: BLE001
        db_status = f"error: {exc}"

    return {
        "status": "ok" if db_status == "healthy" else "degraded",
        "app_name": settings.app_name,
        "environment": settings.app_env,
        "database": db_status,
        "counts": {
            "students": student_count,
            "placements": placement_count,
            "calls": call_count,
            "campaigns": campaign_count,
            "mock_interviews": interview_count,
        },
        "integrations": {
            "gemini": "configured" if settings.gemini_api_key else "not_configured",
            "sarvam": "configured" if settings.sarvam_api_key else "not_configured",
            "twilio": "configured"
            if (settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_phone_number)
            else "not_configured",
        },
        "recent_errors": recent_errors,
        "demo_data_notice": "All seeded students and placement drives are fictional demonstration data.",
    }
