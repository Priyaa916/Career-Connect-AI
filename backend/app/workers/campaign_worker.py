"""Concurrent Outbound Campaign Worker Pool with rate limiting, deduplication, and retries."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.resilience import AsyncRateLimiter, is_retryable_call_error
from app.database.session import SessionLocal
from app.models.call_log import CallLog
from app.models.campaign import CampaignRecipient, OutboundCampaign
from app.models.placement import Placement
from app.models.student import Student
from app.services.call_session_service import CallSessionService
from app.services.eligibility_service import evaluate_eligibility

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def refresh_campaign_counters(db: Session, campaign_id: str) -> Optional[OutboundCampaign]:
    """Recompute campaign progress counters accurately from CampaignRecipient rows."""
    campaign = (
        db.query(OutboundCampaign)
        .filter(OutboundCampaign.campaign_id == campaign_id)
        .first()
    )
    if not campaign:
        return None

    rows = (
        db.query(CampaignRecipient.status)
        .filter(CampaignRecipient.campaign_id == campaign_id)
        .all()
    )
    counts = {
        "pending": 0,
        "retry_scheduled": 0,
        "calling": 0,
        "completed": 0,
        "failed": 0,
        "cancelled": 0,
        "skipped": 0,
    }
    for (st,) in rows:
        counts[st] = counts.get(st, 0) + 1

    campaign.total_recipients = len(rows)
    campaign.pending_count = counts["pending"] + counts["retry_scheduled"]
    campaign.in_progress_count = counts["calling"]
    campaign.completed_count = counts["completed"]
    campaign.failed_count = counts["failed"]
    campaign.cancelled_count = counts["cancelled"]
    campaign.skipped_count = counts["skipped"]

    if (
        campaign.status == "running"
        and campaign.pending_count == 0
        and campaign.in_progress_count == 0
    ):
        campaign.status = "completed"
        campaign.completed_at = _utcnow()

    db.commit()
    db.refresh(campaign)
    return campaign


class CampaignManager:
    """Manages outbound campaign creation, preview, lifecycle, and concurrent worker tasks."""

    def __init__(self) -> None:
        self._tasks: Dict[str, asyncio.Task] = {}
        self._pause_events: Dict[str, asyncio.Event] = {}

    def preview_eligible_students(
        self,
        *,
        db: Session,
        drive_code: Optional[str] = None,
        student_ids: Optional[List[str]] = None,
        include_ineligible: bool = False,
    ) -> Dict[str, Any]:
        placement: Optional[Placement] = None
        if drive_code:
            placement = db.query(Placement).filter(Placement.drive_code == drive_code).first()
            if not placement:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Placement drive '{drive_code}' not found.",
                )

        query = db.query(Student)
        if student_ids:
            query = query.filter(Student.student_id.in_(student_ids))
        students = query.order_by(Student.student_id.asc()).all()

        selected: List[Dict[str, Any]] = []
        excluded: List[Dict[str, Any]] = []

        for student in students:
            reasons: List[str] = []
            eligible = True

            if placement is not None:
                eligible, _, _, elig_reasons = evaluate_eligibility(student, placement)
                if not eligible:
                    reasons.extend(elig_reasons)

            if not student.call_consent:
                reasons.append("Excluded: student has call_consent=false.")

            item = {
                "student_id": student.student_id,
                "full_name": student.full_name,
                "phone_number": student.phone_number,
                "branch": student.branch,
                "cgpa": student.cgpa,
                "preferred_language": student.preferred_language,
                "call_consent": student.call_consent,
                "eligible": eligible,
                "reasons": reasons,
            }
            if eligible and student.call_consent:
                selected.append(item)
            elif include_ineligible or not student.call_consent:
                excluded.append(item)

        return {
            "drive_code": drive_code,
            "total_evaluated": len(students),
            "selected_count": len(selected),
            "excluded_count": len(excluded),
            "selected": selected,
            "excluded": excluded,
        }

    def create_campaign(
        self,
        *,
        db: Session,
        name: str,
        drive_code: Optional[str] = None,
        purpose: str = "placement_notification",
        student_ids: Optional[List[str]] = None,
        idempotency_key: Optional[str] = None,
        custom_message: Optional[str] = None,
        max_concurrency: Optional[int] = None,
        rate_limit_per_minute: Optional[int] = None,
        max_retries: Optional[int] = None,
        scheduled_at: Optional[datetime] = None,
    ) -> OutboundCampaign:
        if idempotency_key:
            existing = (
                db.query(OutboundCampaign)
                .filter(OutboundCampaign.idempotency_key == idempotency_key)
                .first()
            )
            if existing:
                return existing

        settings = get_settings()
        preview = self.preview_eligible_students(
            db=db,
            drive_code=drive_code,
            student_ids=student_ids,
            include_ineligible=False,
        )

        campaign_id = f"camp-{uuid.uuid4().hex[:12]}"
        campaign = OutboundCampaign(
            campaign_id=campaign_id,
            name=name.strip(),
            drive_code=drive_code,
            purpose=purpose,
            status="scheduled" if scheduled_at else "draft",
            idempotency_key=idempotency_key,
            custom_message=custom_message,
            max_concurrency=max(1, int(max_concurrency or settings.outbound_max_concurrency)),
            rate_limit_per_minute=max(1, int(rate_limit_per_minute or settings.outbound_rate_limit_per_minute)),
            max_retries=max(0, int(max_retries if max_retries is not None else settings.outbound_max_retries)),
            scheduled_at=scheduled_at,
        )
        db.add(campaign)
        db.flush()

        # Deduplicate students cleanly so a student is never enqueued twice in the same campaign
        seen_sids: set[str] = set()
        for entry in preview["selected"]:
            sid = entry["student_id"]
            if sid in seen_sids:
                continue
            seen_sids.add(sid)
            db.add(
                CampaignRecipient(
                    campaign_id=campaign_id,
                    student_id=sid,
                    phone_number=entry["phone_number"],
                    status="pending",
                )
            )

        db.commit()
        return refresh_campaign_counters(db, campaign_id) or campaign

    def add_students_to_campaign(
        self,
        *,
        db: Session,
        campaign_id: str,
        student_ids: List[str],
    ) -> Dict[str, int]:
        campaign = (
            db.query(OutboundCampaign)
            .filter(OutboundCampaign.campaign_id == campaign_id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")

        existing_sids = {
            r[0]
            for r in db.query(CampaignRecipient.student_id)
            .filter(CampaignRecipient.campaign_id == campaign_id)
            .all()
        }
        added = 0
        skipped_duplicate = 0
        skipped_no_consent = 0

        for student in db.query(Student).filter(Student.student_id.in_(student_ids)).all():
            if student.student_id in existing_sids:
                skipped_duplicate += 1
                continue
            if not student.call_consent:
                skipped_no_consent += 1
                continue
            db.add(
                CampaignRecipient(
                    campaign_id=campaign_id,
                    student_id=student.student_id,
                    phone_number=student.phone_number,
                    status="pending",
                )
            )
            existing_sids.add(student.student_id)
            added += 1

        db.commit()
        refresh_campaign_counters(db, campaign_id)
        return {
            "added": added,
            "skipped_duplicate": skipped_duplicate,
            "skipped_no_consent": skipped_no_consent,
        }

    def start_campaign(
        self,
        *,
        db: Session,
        campaign_id: str,
        call_service_factory: Callable[[], CallSessionService],
        session_factory: Callable[[], Session] = SessionLocal,
        run_in_background: bool = True,
    ) -> OutboundCampaign:
        campaign = (
            db.query(OutboundCampaign)
            .filter(OutboundCampaign.campaign_id == campaign_id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")
        if campaign.status == "cancelled":
            raise HTTPException(status_code=400, detail="Cannot start a cancelled campaign.")
        if campaign.status == "completed":
            return campaign

        campaign.status = "running"
        if campaign.started_at is None:
            campaign.started_at = _utcnow()
        db.commit()
        refresh_campaign_counters(db, campaign_id)

        pause_ev = self._pause_events.setdefault(campaign_id, asyncio.Event())
        pause_ev.set()

        if run_in_background:
            existing_task = self._tasks.get(campaign_id)
            if existing_task is None or existing_task.done():
                task = asyncio.create_task(
                    self.run_campaign_worker(
                        campaign_id=campaign_id,
                        call_service_factory=call_service_factory,
                        session_factory=session_factory,
                    )
                )
                self._tasks[campaign_id] = task

        db.refresh(campaign)
        return campaign

    def pause_campaign(self, *, db: Session, campaign_id: str) -> OutboundCampaign:
        campaign = (
            db.query(OutboundCampaign)
            .filter(OutboundCampaign.campaign_id == campaign_id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")
        if campaign.status in {"completed", "cancelled"}:
            raise HTTPException(status_code=400, detail=f"Cannot pause a {campaign.status} campaign.")

        campaign.status = "paused"
        db.commit()
        if campaign_id in self._pause_events:
            self._pause_events[campaign_id].clear()
        return refresh_campaign_counters(db, campaign_id) or campaign

    def resume_campaign(
        self,
        *,
        db: Session,
        campaign_id: str,
        call_service_factory: Callable[[], CallSessionService],
        session_factory: Callable[[], Session] = SessionLocal,
    ) -> OutboundCampaign:
        return self.start_campaign(
            db=db,
            campaign_id=campaign_id,
            call_service_factory=call_service_factory,
            session_factory=session_factory,
            run_in_background=True,
        )

    def cancel_campaign(self, *, db: Session, campaign_id: str) -> OutboundCampaign:
        campaign = (
            db.query(OutboundCampaign)
            .filter(OutboundCampaign.campaign_id == campaign_id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")

        campaign.status = "cancelled"
        campaign.completed_at = _utcnow()
        (
            db.query(CampaignRecipient)
            .filter(
                CampaignRecipient.campaign_id == campaign_id,
                CampaignRecipient.status.in_(["pending", "retry_scheduled"]),
            )
            .update({"status": "cancelled"}, synchronize_session=False)
        )
        db.commit()
        if campaign_id in self._pause_events:
            self._pause_events[campaign_id].set()
        return refresh_campaign_counters(db, campaign_id) or campaign

    def schedule_campaign(
        self,
        *,
        db: Session,
        campaign_id: str,
        scheduled_at: datetime,
    ) -> OutboundCampaign:
        campaign = (
            db.query(OutboundCampaign)
            .filter(OutboundCampaign.campaign_id == campaign_id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")
        if campaign.status in {"completed", "cancelled"}:
            raise HTTPException(status_code=400, detail=f"Cannot schedule a {campaign.status} campaign.")
        campaign.scheduled_at = scheduled_at
        if campaign.status == "draft":
            campaign.status = "scheduled"
        db.commit()
        db.refresh(campaign)
        return campaign

    def dispatch_due_scheduled_campaigns(
        self,
        *,
        db: Session,
        call_service_factory: Callable[[], CallSessionService],
        session_factory: Callable[[], Session] = SessionLocal,
        run_in_background: bool = True,
    ) -> List[str]:
        now = _utcnow()
        due = (
            db.query(OutboundCampaign)
            .filter(
                OutboundCampaign.status == "scheduled",
                OutboundCampaign.scheduled_at.isnot(None),
            )
            .all()
        )
        started_ids: List[str] = []
        for camp in due:
            sched = camp.scheduled_at
            if sched is None:
                continue
            if sched.tzinfo is None:
                sched = sched.replace(tzinfo=timezone.utc)
            if sched <= now:
                self.start_campaign(
                    db=db,
                    campaign_id=camp.campaign_id,
                    call_service_factory=call_service_factory,
                    session_factory=session_factory,
                    run_in_background=run_in_background,
                )
                started_ids.append(camp.campaign_id)
        return started_ids

    async def run_campaign_worker(
        self,
        *,
        campaign_id: str,
        call_service_factory: Callable[[], CallSessionService],
        session_factory: Callable[[], Session] = SessionLocal,
        backoff_base_seconds: Optional[float] = None,
    ) -> None:
        """Process campaign recipients concurrently up to campaign.max_concurrency."""
        settings = get_settings()
        base_backoff = (
            backoff_base_seconds
            if backoff_base_seconds is not None
            else float(settings.outbound_retry_backoff_seconds)
        )

        with session_factory() as db:
            campaign = (
                db.query(OutboundCampaign)
                .filter(OutboundCampaign.campaign_id == campaign_id)
                .first()
            )
            if not campaign:
                return
            concurrency = max(1, campaign.max_concurrency)
            rate_limit = max(1, campaign.rate_limit_per_minute)
            max_retries = max(0, campaign.max_retries)

        semaphore = asyncio.Semaphore(concurrency)
        limiter = AsyncRateLimiter(rate_limit)
        pause_ev = self._pause_events.setdefault(campaign_id, asyncio.Event())
        if not pause_ev.is_set():
            pause_ev.set()

        while True:
            with session_factory() as db:
                camp = (
                    db.query(OutboundCampaign)
                    .filter(OutboundCampaign.campaign_id == campaign_id)
                    .first()
                )
                if not camp or camp.status in {"cancelled", "completed"}:
                    break
                if camp.status == "paused":
                    pause_ev.clear()

            if not pause_ev.is_set():
                await pause_ev.wait()
                continue

            # Fetch batch of immediately runnable recipients
            now = _utcnow()
            with session_factory() as db:
                candidates = (
                    db.query(CampaignRecipient)
                    .filter(
                        CampaignRecipient.campaign_id == campaign_id,
                        CampaignRecipient.status.in_(["pending", "retry_scheduled"]),
                    )
                    .order_by(CampaignRecipient.id.asc())
                    .limit(concurrency * 2)
                    .all()
                )

                due_ids: List[int] = []
                future_waits: List[float] = []
                for rec in candidates:
                    retry_at = rec.next_retry_at
                    if retry_at is not None and retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    if rec.status == "retry_scheduled" and retry_at is not None and retry_at > now:
                        future_waits.append((retry_at - now).total_seconds())
                    else:
                        due_ids.append(rec.id)

            if not due_ids:
                if future_waits:
                    await asyncio.sleep(min(max(min(future_waits), 0.05), 1.0))
                    continue

                with session_factory() as db:
                    refresh_campaign_counters(db, campaign_id)
                break

            async def _dispatch_one(rec_id: int) -> None:
                async with semaphore:
                    await limiter.acquire()
                    await self._process_recipient(
                        campaign_id=campaign_id,
                        recipient_id=rec_id,
                        max_retries=max_retries,
                        base_backoff=base_backoff,
                        call_service_factory=call_service_factory,
                        session_factory=session_factory,
                    )

            await asyncio.gather(*[_dispatch_one(rid) for rid in due_ids])

    async def _process_recipient(
        self,
        *,
        campaign_id: str,
        recipient_id: int,
        max_retries: int,
        base_backoff: float,
        call_service_factory: Callable[[], CallSessionService],
        session_factory: Callable[[], Session],
    ) -> None:
        with session_factory() as db:
            camp = (
                db.query(OutboundCampaign)
                .filter(OutboundCampaign.campaign_id == campaign_id)
                .first()
            )
            if not camp or camp.status != "running":
                return

            # Atomic claim to prevent duplicate concurrent dialing of the same recipient
            updated = (
                db.query(CampaignRecipient)
                .filter(
                    CampaignRecipient.id == recipient_id,
                    CampaignRecipient.status.in_(["pending", "retry_scheduled"]),
                )
                .update({"status": "calling"}, synchronize_session=False)
            )
            db.commit()
            if updated == 0:
                return

            rec = db.query(CampaignRecipient).filter(CampaignRecipient.id == recipient_id).first()
            student = db.query(Student).filter(Student.student_id == rec.student_id).first() if rec else None
            if not rec or not student:
                return

            if not student.call_consent:
                rec.status = "skipped"
                rec.last_error = "Student revoked call consent."
                db.commit()
                refresh_campaign_counters(db, campaign_id)
                return

            drive_code = camp.drive_code
            purpose = camp.purpose
            custom_message = camp.custom_message
            student_id = rec.student_id
            current_retry = rec.retry_count

        call_service = call_service_factory()
        try:
            with session_factory() as db:
                result = await call_service.initiate_outbound_call(
                    db=db,
                    student_id=student_id,
                    drive_code=drive_code,
                    purpose=purpose,
                    custom_message=custom_message,
                    campaign_id=campaign_id,
                    campaign_item_id=recipient_id,
                    retry_count=current_retry,
                )

            with session_factory() as db:
                rec = db.query(CampaignRecipient).filter(CampaignRecipient.id == recipient_id).first()
                if not rec:
                    return
                rec.last_call_id = result.get("call_id")
                if result.get("ok"):
                    # Keep calling until Twilio status callback completes (or mark completed if mock/sync)
                    if result.get("status") == "completed":
                        rec.status = "completed"
                else:
                    err_code = result.get("error_code")
                    err_msg = result.get("error_message") or err_code
                    rec.last_error = err_msg
                    history = list(rec.retry_history or [])
                    if is_retryable_call_error(err_code) and rec.retry_count < max_retries:
                        rec.retry_count += 1
                        max_delay = float(get_settings().outbound_max_retry_delay_seconds)
                        delay = min(max_delay, base_backoff * (2 ** (rec.retry_count - 1)))
                        next_at = _utcnow() + timedelta(seconds=delay)
                        rec.next_retry_at = next_at
                        rec.status = "retry_scheduled"
                        history.append(
                            {
                                "attempt": rec.retry_count,
                                "call_id": result.get("call_id"),
                                "error_code": err_code,
                                "error_details": err_msg,
                                "backoff_seconds": delay,
                                "scheduled_retry_at": next_at.isoformat(),
                                "timestamp": _utcnow().isoformat(),
                            }
                        )
                    else:
                        rec.status = "failed"
                        history.append(
                            {
                                "attempt": rec.retry_count + 1,
                                "call_id": result.get("call_id"),
                                "error_code": err_code,
                                "error_details": err_msg,
                                "terminal": True,
                                "timestamp": _utcnow().isoformat(),
                            }
                        )
                    rec.retry_history = history
                db.commit()
                refresh_campaign_counters(db, campaign_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Worker error for recipient %s in campaign %s", recipient_id, campaign_id)
            with session_factory() as db:
                rec = db.query(CampaignRecipient).filter(CampaignRecipient.id == recipient_id).first()
                if rec:
                    rec.last_error = str(exc)[:300]
                    history = list(rec.retry_history or [])
                    if rec.retry_count < max_retries:
                        rec.retry_count += 1
                        max_delay = float(get_settings().outbound_max_retry_delay_seconds)
                        delay = min(max_delay, base_backoff * (2 ** (rec.retry_count - 1)))
                        next_at = _utcnow() + timedelta(seconds=delay)
                        rec.next_retry_at = next_at
                        rec.status = "retry_scheduled"
                        history.append(
                            {
                                "attempt": rec.retry_count,
                                "error_code": "worker_exception",
                                "error_details": rec.last_error,
                                "backoff_seconds": delay,
                                "scheduled_retry_at": next_at.isoformat(),
                                "timestamp": _utcnow().isoformat(),
                            }
                        )
                    else:
                        rec.status = "failed"
                    rec.retry_history = history
                    db.commit()
                    refresh_campaign_counters(db, campaign_id)

    def get_worker_health(self, db: Session) -> Dict[str, Any]:
        settings = get_settings()
        running_campaigns = db.query(OutboundCampaign).filter(OutboundCampaign.status == "running").count()
        paused_campaigns = db.query(OutboundCampaign).filter(OutboundCampaign.status == "paused").count()
        active_calls = db.query(CampaignRecipient).filter(CampaignRecipient.status == "calling").count()
        queued_calls = (
            db.query(CampaignRecipient)
            .filter(CampaignRecipient.status.in_(["pending", "retry_scheduled"]))
            .count()
        )
        active_tasks = sum(1 for t in self._tasks.values() if not t.done())
        return {
            "status": "ok",
            "mode": "local_asyncio_worker_pool",
            "active_worker_tasks": active_tasks,
            "running_campaigns": running_campaigns,
            "paused_campaigns": paused_campaigns,
            "active_calls_in_flight": active_calls,
            "queued_recipients": queued_calls,
            "config": {
                "max_concurrency": settings.outbound_max_concurrency,
                "rate_limit_per_minute": settings.outbound_rate_limit_per_minute,
                "max_retries": settings.outbound_max_retries,
                "retry_backoff_seconds": settings.outbound_retry_backoff_seconds,
                "max_retry_delay_seconds": settings.outbound_max_retry_delay_seconds,
            },
            "production_scaling_note": "For distributed multi-node scale, swap asyncio queue for Redis + Celery/ARQ workers.",
        }


_campaign_manager_singleton: Optional[CampaignManager] = None


def get_campaign_manager() -> CampaignManager:
    global _campaign_manager_singleton
    if _campaign_manager_singleton is None:
        _campaign_manager_singleton = CampaignManager()
    return _campaign_manager_singleton
