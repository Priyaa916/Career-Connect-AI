"""Idempotent database seeding from data/students.csv and data/placements.json."""

import csv
import json
from datetime import date
from pathlib import Path
from typing import Dict

from sqlalchemy.orm import Session

from app.core.config import DATA_DIR
from app.database.session import SessionLocal, init_db
from app.models.placement import Placement
from app.models.student import Student


def _parse_bool(value: str) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def seed_students_from_csv(db: Session, csv_path: Path | None = None) -> int:
    """Seed fictional student records if not already present. Returns count inserted."""
    path = csv_path or (DATA_DIR / "students.csv")
    if not path.exists():
        return 0

    existing_ids = {row[0] for row in db.query(Student.student_id).all()}
    inserted = 0

    with path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            sid = row["student_id"].strip()
            if sid in existing_ids:
                continue

            backlog_count = int(row.get("backlog_count") or 0)
            has_backlog = _parse_bool(row.get("has_active_backlog", "false")) or backlog_count > 0
            skills = [s.strip() for s in (row.get("technical_skills") or "").split("|") if s.strip()]

            student = Student(
                student_id=sid,
                full_name=row["full_name"].strip(),
                phone_number=row["phone_number"].strip(),
                email=row["email"].strip(),
                branch=row["branch"].strip().upper(),
                graduation_year=int(row["graduation_year"]),
                cgpa=float(row["cgpa"]),
                backlog_count=backlog_count,
                has_active_backlog=has_backlog,
                technical_skills=skills,
                preferred_job_role=row["preferred_job_role"].strip(),
                placement_prep_status=row.get("placement_prep_status", "In Progress").strip(),
                preferred_language=row.get("preferred_language", "English").strip(),
                call_consent=_parse_bool(row.get("call_consent", "true")),
                is_demo_data=_parse_bool(row.get("is_demo_data", "true")),
            )
            db.add(student)
            existing_ids.add(sid)
            inserted += 1

    if inserted:
        db.commit()
    return inserted


def seed_placements_from_json(db: Session, json_path: Path | None = None) -> int:
    """Seed fictional placement drives if not already present. Returns count inserted."""
    path = json_path or (DATA_DIR / "placements.json")
    if not path.exists():
        return 0

    existing_codes = {row[0] for row in db.query(Placement.drive_code).all()}
    records = json.loads(path.read_text(encoding="utf-8"))
    inserted = 0

    for item in records:
        code = item["drive_code"].strip()
        if code in existing_codes:
            continue

        placement = Placement(
            drive_code=code,
            company_name=item["company_name"].strip(),
            job_role=item["job_role"].strip(),
            eligibility_criteria=item["eligibility_criteria"].strip(),
            min_cgpa=float(item["min_cgpa"]),
            max_backlogs_allowed=int(item.get("max_backlogs_allowed", 0)),
            eligible_branches=[b.strip().upper() for b in item.get("eligible_branches", [])],
            required_skills=[s.strip() for s in item.get("required_skills", [])],
            salary_package=item["salary_package"].strip(),
            job_location=item["job_location"].strip(),
            application_deadline=date.fromisoformat(item["application_deadline"]),
            assessment_date=date.fromisoformat(item["assessment_date"]) if item.get("assessment_date") else None,
            interview_date=date.fromisoformat(item["interview_date"]) if item.get("interview_date") else None,
            selection_process=item.get("selection_process", []),
            status=item.get("status", "Open"),
            is_demo_data=bool(item.get("is_demo_data", True)),
            data_disclaimer=item.get(
                "data_disclaimer", "Fictional demonstration data for CareerConnect AI"
            ),
        )
        db.add(placement)
        existing_codes.add(code)
        inserted += 1

    if inserted:
        db.commit()
    return inserted


def seed_database(db: Session) -> Dict[str, int]:
    """Run all idempotent seed loaders."""
    students_inserted = seed_students_from_csv(db)
    placements_inserted = seed_placements_from_json(db)
    return {
        "students_inserted": students_inserted,
        "placements_inserted": placements_inserted,
    }


if __name__ == "__main__":
    init_db()
    with SessionLocal() as session:
        summary = seed_database(session)
    print(f"Database seeded: {summary}")
