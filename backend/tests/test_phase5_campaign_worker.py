"""Phase 5 tests: campaign creation, consent, deduplication, concurrency and retries."""

import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.database.seed import seed_database
from app.database.session import Base
from app.models.campaign import CampaignRecipient, OutboundCampaign
from app.models.student import Student
from app.workers.campaign_worker import CampaignManager


@pytest.fixture
def db_factory(tmp_path: Path):
    """Create an isolated SQLite database with seeded demo data."""
    db_file = tmp_path / "test_phase5.db"

    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={
            "check_same_thread": False,
            "timeout": 30,
        },
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    from app.models import call_log, campaign, placement, student  # noqa: F401

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    with TestingSessionLocal() as db:
        seed_database(db)

    yield TestingSessionLocal

    engine.dispose()


@pytest.fixture
def manager():
    return CampaignManager()


def get_consented_students(db, limit=6):
    return (
        db.query(Student)
        .filter(Student.call_consent.is_(True))
        .order_by(Student.student_id.asc())
        .limit(limit)
        .all()
    )


def create_test_campaign(manager, db, student_ids, **kwargs):
    return manager.create_campaign(
        db=db,
        name="Phase 5 Test Campaign",
        student_ids=student_ids,
        max_concurrency=kwargs.get("max_concurrency", 3),
        rate_limit_per_minute=kwargs.get("rate_limit_per_minute", 10000),
        max_retries=kwargs.get("max_retries", 1),
        idempotency_key=kwargs.get("idempotency_key"),
    )


def test_preview_excludes_students_without_call_consent(db_factory, manager):
    with db_factory() as db:
        preview = manager.preview_eligible_students(db=db)

        assert preview["total_evaluated"] > 0
        assert preview["selected_count"] + preview["excluded_count"] >= 0

        selected_ids = {
            student["student_id"] for student in preview["selected"]
        }

        for student in preview["selected"]:
            assert student["call_consent"] is True

        for student in preview["excluded"]:
            if not student["call_consent"]:
                assert student["student_id"] not in selected_ids


def test_preview_raises_error_for_unknown_placement(db_factory, manager):
    with db_factory() as db:
        with pytest.raises(HTTPException) as exc:
            manager.preview_eligible_students(
                db=db,
                drive_code="UNKNOWN-DRIVE",
            )

        assert exc.value.status_code == 404


def test_create_campaign_and_prevent_duplicate_creation(db_factory, manager):
    with db_factory() as db:
        students = get_consented_students(db, limit=3)
        assert len(students) >= 1

        student_ids = [s.student_id for s in students]

        campaign = create_test_campaign(
            manager,
            db,
            student_ids,
            idempotency_key="phase5-idempotency-test",
        )

        assert campaign.status == "draft"
        assert campaign.campaign_id.startswith("camp-")
        assert campaign.max_concurrency == 3
        assert campaign.max_retries == 1
        assert campaign.total_recipients == len(student_ids)

        recipients = (
            db.query(CampaignRecipient)
            .filter(CampaignRecipient.campaign_id == campaign.campaign_id)
            .all()
        )

        assert len(recipients) == len(student_ids)
        assert all(r.status == "pending" for r in recipients)

        duplicate = create_test_campaign(
            manager,
            db,
            student_ids,
            idempotency_key="phase5-idempotency-test",
        )

        assert duplicate.campaign_id == campaign.campaign_id

        total_campaigns = (
            db.query(OutboundCampaign)
            .filter(
                OutboundCampaign.idempotency_key == "phase5-idempotency-test"
            )
            .count()
        )

        assert total_campaigns == 1


def test_create_campaign_deduplicates_students(db_factory, manager):
    with db_factory() as db:
        students = get_consented_students(db, limit=2)
        assert len(students) >= 1

        student_id = students[0].student_id

        campaign = create_test_campaign(
            manager,
            db,
            [student_id, student_id, student_id],
        )

        recipients = (
            db.query(CampaignRecipient)
            .filter(CampaignRecipient.campaign_id == campaign.campaign_id)
            .all()
        )

        assert len(recipients) == 1
        assert recipients[0].student_id == student_id


def test_add_students_skips_duplicates_and_no_consent(db_factory, manager):
    with db_factory() as db:
        consented = get_consented_students(db, limit=3)

        no_consent = (
            db.query(Student)
            .filter(Student.call_consent.is_(False))
            .first()
        )

        assert len(consented) >= 2
        assert no_consent is not None

        first_id = consented[0].student_id
        second_id = consented[1].student_id

        campaign = create_test_campaign(manager, db, [first_id])

        result = manager.add_students_to_campaign(
            db=db,
            campaign_id=campaign.campaign_id,
            student_ids=[
                first_id,
                second_id,
                no_consent.student_id,
            ],
        )

        assert result["added"] == 1
        assert result["skipped_duplicate"] == 1
        assert result["skipped_no_consent"] == 1

        recipients = (
            db.query(CampaignRecipient)
            .filter(CampaignRecipient.campaign_id == campaign.campaign_id)
            .all()
        )

        assert len(recipients) == 2


def test_add_students_to_unknown_campaign_raises_404(db_factory, manager):
    with db_factory() as db:
        with pytest.raises(HTTPException) as exc:
            manager.add_students_to_campaign(
                db=db,
                campaign_id="unknown-campaign",
                student_ids=[],
            )

        assert exc.value.status_code == 404


def test_campaign_lifecycle_start_pause_and_cancel(db_factory, manager):
    with db_factory() as db:
        student = get_consented_students(db, limit=1)[0]

        campaign = create_test_campaign(
            manager,
            db,
            [student.student_id],
        )

        started = manager.start_campaign(
            db=db,
            campaign_id=campaign.campaign_id,
            call_service_factory=lambda: None,
            run_in_background=False,
        )

        assert started.status == "running"
        assert started.started_at is not None

        paused = manager.pause_campaign(
            db=db,
            campaign_id=campaign.campaign_id,
        )

        assert paused.status == "paused"

        cancelled = manager.cancel_campaign(
            db=db,
            campaign_id=campaign.campaign_id,
        )

        assert cancelled.status == "cancelled"

        recipient = (
            db.query(CampaignRecipient)
            .filter(
                CampaignRecipient.campaign_id == campaign.campaign_id
            )
            .first()
        )

        assert recipient.status == "cancelled"

        with pytest.raises(HTTPException):
            manager.start_campaign(
                db=db,
                campaign_id=campaign.campaign_id,
                call_service_factory=lambda: None,
                run_in_background=False,
            )


class FakeCallService:
    """Fake outbound service for testing without real Twilio calls."""

    def __init__(self, delay=0.03):
        self.delay = delay
        self.active = 0
        self.max_active = 0
        self.total_calls = 0

    async def initiate_outbound_call(self, **kwargs):
        self.active += 1
        self.total_calls += 1

        call_number = self.total_calls
        self.max_active = max(self.max_active, self.active)

        print(f"\nFAKE CALL STARTED: {call_number}")

        try:
            await asyncio.sleep(self.delay)

            print(f"FAKE CALL COMPLETED: {call_number}")

            return {
                "ok": True,
                "status": "completed",
                "call_id": f"fake-call-{call_number}",
            }

        finally:
            self.active -= 1


def test_worker_respects_configured_concurrency(db_factory, manager):
    fake_service = FakeCallService(delay=0.03)

    with db_factory() as db:
        students = get_consented_students(db, limit=6)
        assert len(students) >= 5

        campaign = create_test_campaign(
            manager,
            db,
            [s.student_id for s in students],
            max_concurrency=3,
            rate_limit_per_minute=10000,
        )

        campaign_id = campaign.campaign_id

        # Important: start the campaign before running its worker.
        started = manager.start_campaign(
            db=db,
            campaign_id=campaign_id,
            call_service_factory=lambda: fake_service,
            run_in_background=False,
        )

        assert started.status == "running"

    asyncio.run(
        asyncio.wait_for(
            manager.run_campaign_worker(
                campaign_id=campaign_id,
                call_service_factory=lambda: fake_service,
                session_factory=db_factory,
                backoff_base_seconds=0.01,
            ),
            timeout=30,
        )
    )

    with db_factory() as db:
        updated_campaign = (
            db.query(OutboundCampaign)
            .filter(OutboundCampaign.campaign_id == campaign_id)
            .first()
        )

        recipients = (
            db.query(CampaignRecipient)
            .filter(CampaignRecipient.campaign_id == campaign_id)
            .all()
        )

        assert updated_campaign.status == "completed"
        assert updated_campaign.completed_count == len(students)
        assert all(r.status == "completed" for r in recipients)

        assert fake_service.total_calls == len(students)
        assert fake_service.max_active <= 3
        assert fake_service.max_active >= 2


class FlakyCallService:
    """Raises an exception once, then succeeds on retry."""

    def __init__(self):
        self.attempts = 0

    async def initiate_outbound_call(self, **kwargs):
        self.attempts += 1

        if self.attempts == 1:
            raise RuntimeError("Temporary simulated network failure")

        return {
            "ok": True,
            "status": "completed",
            "call_id": "fake-retry-success",
        }


def test_worker_retries_after_temporary_exception(db_factory, manager):
    with db_factory() as db:
        student = get_consented_students(db, limit=1)[0]

        campaign = create_test_campaign(
            manager,
            db,
            [student.student_id],
            max_concurrency=1,
            max_retries=1,
            rate_limit_per_minute=10000,
        )

        campaign_id = campaign.campaign_id

        started = manager.start_campaign(
            db=db,
            campaign_id=campaign_id,
            call_service_factory=lambda: None,
            run_in_background=False,
        )

        assert started.status == "running"

    flaky_service = FlakyCallService()

    asyncio.run(
        asyncio.wait_for(
            manager.run_campaign_worker(
                campaign_id=campaign_id,
                call_service_factory=lambda: flaky_service,
                session_factory=db_factory,
                backoff_base_seconds=0.01,
            ),
            timeout=30,
        )
    )

    with db_factory() as db:
        recipient = (
            db.query(CampaignRecipient)
            .filter(CampaignRecipient.campaign_id == campaign_id)
            .first()
        )

        campaign = (
            db.query(OutboundCampaign)
            .filter(OutboundCampaign.campaign_id == campaign_id)
            .first()
        )

        assert flaky_service.attempts == 2
        assert recipient.retry_count == 1
        assert recipient.status == "completed"
        assert recipient.last_call_id == "fake-retry-success"
        assert campaign.status == "completed"