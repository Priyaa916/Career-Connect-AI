"""Phase 1 test suite: Database seeding, Student CRUD, Placement CRUD, and Eligibility matching."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.database.seed import seed_database
from app.database.session import Base, get_db
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_careerconnect.db"
    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(test_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    from app.models import placement, student  # noqa: F401

    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_database(db)

    app = create_app(seed_on_startup=False)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal


def test_seed_counts_and_idempotency(client):
    test_client, session_factory = client

    health_resp = test_client.get("/api/v1/health")
    assert health_resp.status_code == 200
    payload = health_resp.json()
    assert payload["status"] == "ok"
    assert payload["counts"]["students"] >= 30
    assert payload["counts"]["placements"] >= 10

    # Re-running seed_database must insert 0 duplicates
    with session_factory() as db:
        second_run = seed_database(db)
        assert second_run["students_inserted"] == 0
        assert second_run["placements_inserted"] == 0


def test_student_crud_and_filters(client):
    test_client, _ = client

    # List & filter
    resp = test_client.get("/api/v1/students", params={"branch": "CSE", "preferred_language": "English"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] > 0
    assert all(s["branch"] == "CSE" and s["preferred_language"] == "English" for s in data["items"])
    assert all(s["is_demo_data"] is True for s in data["items"])

    # Create student
    new_student = {
        "student_id": "CC2027999",
        "full_name": "Test Student",
        "phone_number": "+919000009999",
        "email": "test.student@demo.careerconnect.edu",
        "branch": "ece",
        "graduation_year": 2027,
        "cgpa": 8.4,
        "backlog_count": 0,
        "technical_skills": ["Python", "SQL", "FastAPI"],
        "preferred_job_role": "Backend Developer",
        "placement_prep_status": "Ready",
        "preferred_language": "Hinglish",
        "call_consent": True,
    }
    create_resp = test_client.post("/api/v1/students", json=new_student)
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["branch"] == "ECE"
    assert created["backlog_status"] == "No Active Backlogs"

    # Duplicate check
    dup_resp = test_client.post("/api/v1/students", json=new_student)
    assert dup_resp.status_code == 409

    # Get by student_id
    get_resp = test_client.get("/api/v1/students/CC2027999")
    assert get_resp.status_code == 200
    assert get_resp.json()["full_name"] == "Test Student"

    # Patch update (including backlog sync)
    patch_resp = test_client.patch(
        "/api/v1/students/CC2027999",
        json={"cgpa": 8.65, "backlog_count": 1, "call_consent": False},
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["cgpa"] == 8.65
    assert updated["has_active_backlog"] is True
    assert updated["call_consent"] is False

    # Patch duplicate email conflict returns 409
    dup_patch = test_client.patch(
        "/api/v1/students/CC2027999",
        json={"email": "aarav.sharma@demo.careerconnect.edu"},
    )
    assert dup_patch.status_code == 409

    # Delete
    del_resp = test_client.delete("/api/v1/students/CC2027999")
    assert del_resp.status_code == 204
    assert test_client.get("/api/v1/students/CC2027999").status_code == 404


def test_student_csv_import(client):
    test_client, _ = client

    csv_content = (
        "student_id,full_name,phone_number,email,branch,graduation_year,cgpa,backlog_count,"
        "has_active_backlog,technical_skills,preferred_job_role,placement_prep_status,"
        "preferred_language,call_consent,is_demo_data\n"
        "CC2027888,CSV Demo Student,+919000008888,csv.demo@demo.careerconnect.edu,IT,2027,8.2,0,false,"
        "Java|SQL|DSA,Java Developer,Ready,Hindi,true,true\n"
        "CC2027889,Conflict Student,+919000000101,conflict@demo.careerconnect.edu,CSE,2027,8.0,0,false,"
        "Python,AI/ML Engineer,Ready,English,true,true\n"
    )
    resp = test_client.post(
        "/api/v1/students/import-csv",
        files={"file": ("upload.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 200
    summary = resp.json()
    assert summary["created"] == 1
    assert summary["skipped"] == 1
    assert len(summary["errors"]) == 1

    fetched = test_client.get("/api/v1/students/CC2027888")
    assert fetched.status_code == 200
    assert fetched.json()["preferred_language"] == "Hindi"


def test_placement_crud_and_eligibility(client):
    test_client, _ = client

    # List placements for CSE with min_cgpa <= 7.5
    resp = test_client.get("/api/v1/placements", params={"branch": "CSE", "student_cgpa": 7.5})
    assert resp.status_code == 200
    drives = resp.json()["items"]
    assert len(drives) > 0
    assert all(d["min_cgpa"] <= 7.5 for d in drives)
    assert all(d["is_demo_data"] is True for d in drives)

    # Create placement
    new_drive = {
        "drive_code": "DRV-2027-999",
        "company_name": "DemoCloud Corp",
        "job_role": "Junior Backend Engineer",
        "eligibility_criteria": "B.Tech CSE/IT with 7.5+ CGPA and 0 backlogs",
        "min_cgpa": 7.5,
        "max_backlogs_allowed": 0,
        "eligible_branches": ["CSE", "IT"],
        "required_skills": ["Python", "SQL", "FastAPI"],
        "salary_package": "11.0 LPA",
        "job_location": "Bengaluru",
        "application_deadline": "2027-03-01",
        "assessment_date": "2027-03-05",
        "interview_date": "2027-03-10",
        "selection_process": ["Coding Test", "Technical Interview", "HR"],
        "status": "Open",
    }
    create_resp = test_client.post("/api/v1/placements", json=new_drive)
    assert create_resp.status_code == 201

    # Duplicate placement returns 409
    assert test_client.post("/api/v1/placements", json=new_drive).status_code == 409

    # Student eligibility evaluation: CC2027007 has CGPA 6.85 and 1 active backlog
    elig_resp = test_client.get("/api/v1/students/CC2027007/eligible-placements")
    assert elig_resp.status_code == 200
    eligible_codes = {item["placement"]["drive_code"] for item in elig_resp.json()}
    assert "DRV-2027-006" in eligible_codes  # NexaGrid allows 6.5 CGPA and 1 backlog
    assert "DRV-2027-002" not in eligible_codes  # VortexAI requires 8.0 CGPA and 0 backlogs

    # Eligible students with consent_only=True
    consent_students = test_client.get(
        "/api/v1/placements/DRV-2027-001/eligible-students", params={"consent_only": True}
    )
    assert consent_students.status_code == 200
    eligible_list = consent_students.json()
    assert len(eligible_list) > 0
    assert all(s["call_consent"] is True and s["cgpa"] >= 7.5 and s["backlog_count"] == 0 for s in eligible_list)

    # Update & delete placement
    patch_resp = test_client.patch("/api/v1/placements/DRV-2027-999", json={"status": "Closed"})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "Closed"

    assert test_client.delete("/api/v1/placements/DRV-2027-999").status_code == 204
    assert test_client.get("/api/v1/placements/DRV-2027-999").status_code == 404
