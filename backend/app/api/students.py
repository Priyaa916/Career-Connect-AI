"""CRUD and CSV import APIs for Module 1 (Student Management)."""

import csv
import io
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.placement import Placement
from app.models.student import Student
from app.schemas.placement import EligibilityMatchOut, PlacementOut
from app.schemas.student import (
    StudentCreate,
    StudentCsvImportResponse,
    StudentListResponse,
    StudentOut,
    StudentUpdate,
)
from app.services.eligibility_service import evaluate_eligibility

router = APIRouter(prefix="/students", tags=["Students"])


def _find_student(db: Session, identifier: str) -> Student:
    """Lookup student by business student_id or numeric primary key."""
    query = db.query(Student)
    if identifier.isdigit():
        student = query.filter(or_(Student.student_id == identifier, Student.id == int(identifier))).first()
    else:
        student = query.filter(Student.student_id == identifier).first()

    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Student '{identifier}' not found.")
    return student


@router.get("", response_model=StudentListResponse)
def list_students(
    q: Optional[str] = Query(default=None, description="Search by ID, name, email, or preferred role"),
    branch: Optional[str] = Query(default=None),
    preferred_language: Optional[str] = Query(default=None),
    placement_prep_status: Optional[str] = Query(default=None),
    call_consent: Optional[bool] = Query(default=None),
    min_cgpa: Optional[float] = Query(default=None, ge=0.0, le=10.0),
    graduation_year: Optional[int] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(Student)

    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Student.student_id.ilike(pattern),
                Student.full_name.ilike(pattern),
                Student.email.ilike(pattern),
                Student.preferred_job_role.ilike(pattern),
            )
        )
    if branch:
        query = query.filter(Student.branch == branch.strip().upper())
    if preferred_language:
        query = query.filter(Student.preferred_language.ilike(preferred_language.strip()))
    if placement_prep_status:
        query = query.filter(Student.placement_prep_status.ilike(placement_prep_status.strip()))
    if call_consent is not None:
        query = query.filter(Student.call_consent == call_consent)
    if min_cgpa is not None:
        query = query.filter(Student.cgpa >= min_cgpa)
    if graduation_year is not None:
        query = query.filter(Student.graduation_year == graduation_year)

    total = query.count()
    items = query.order_by(Student.student_id.asc()).offset(skip).limit(limit).all()
    return StudentListResponse(total=total, skip=skip, limit=limit, items=items)


@router.post("", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
def create_student(payload: StudentCreate, db: Session = Depends(get_db)):
    duplicate = (
        db.query(Student)
        .filter(
            or_(
                Student.student_id == payload.student_id,
                Student.phone_number == payload.phone_number,
                Student.email == payload.email,
            )
        )
        .first()
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A student with the same student_id, phone_number, or email already exists.",
        )

    student = Student(**payload.model_dump())
    db.add(student)
    db.commit()
    db.refresh(student)
    return student


@router.post("/import-csv", response_model=StudentCsvImportResponse)
async def import_students_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Please upload a valid .csv file.")

    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSV must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text))
    created = 0
    updated = 0
    skipped = 0
    errors: List[str] = []

    for idx, row in enumerate(reader, start=2):
        try:
            sid = (row.get("student_id") or "").strip()
            if not sid:
                skipped += 1
                errors.append(f"Row {idx}: missing student_id")
                continue

            raw_skills = row.get("technical_skills") or ""
            delimiter = "|" if "|" in raw_skills else ","
            skills = [s.strip() for s in raw_skills.split(delimiter) if s.strip()]
            backlog_count = int(row.get("backlog_count") or 0)
            has_backlog = str(row.get("has_active_backlog", "false")).strip().lower() in {"true", "1", "yes"} or backlog_count > 0
            consent = str(row.get("call_consent", "true")).strip().lower() in {"true", "1", "yes"}

            validated = StudentCreate(
                student_id=sid,
                full_name=(row.get("full_name") or "").strip(),
                phone_number=(row.get("phone_number") or "").strip(),
                email=(row.get("email") or "").strip(),
                branch=(row.get("branch") or "").strip(),
                graduation_year=int(row.get("graduation_year") or 2027),
                cgpa=float(row.get("cgpa") or 0.0),
                backlog_count=backlog_count,
                has_active_backlog=has_backlog,
                technical_skills=skills,
                preferred_job_role=(row.get("preferred_job_role") or "Software Engineer").strip(),
                placement_prep_status=(row.get("placement_prep_status") or "In Progress").strip(),
                preferred_language=(row.get("preferred_language") or "English").strip(),
                call_consent=consent,
                is_demo_data=str(row.get("is_demo_data", "true")).strip().lower() in {"true", "1", "yes"},
            )

            existing = db.query(Student).filter(Student.student_id == validated.student_id).first()
            conflict = (
                db.query(Student)
                .filter(
                    Student.student_id != validated.student_id,
                    or_(
                        Student.phone_number == validated.phone_number,
                        Student.email == validated.email,
                    ),
                )
                .first()
            )
            if conflict:
                skipped += 1
                errors.append(
                    f"Row {idx}: phone_number or email conflicts with student '{conflict.student_id}'"
                )
                continue

            if existing:
                for field, val in validated.model_dump().items():
                    setattr(existing, field, val)
                updated += 1
            else:
                db.add(Student(**validated.model_dump()))
                created += 1
        except Exception as exc:  # noqa: BLE001
            skipped += 1
            errors.append(f"Row {idx}: {exc}")

    db.commit()
    return StudentCsvImportResponse(created=created, updated=updated, skipped=skipped, errors=errors)


@router.get("/{student_id}", response_model=StudentOut)
def get_student(student_id: str, db: Session = Depends(get_db)):
    return _find_student(db, student_id)


@router.patch("/{student_id}", response_model=StudentOut)
def update_student(student_id: str, payload: StudentUpdate, db: Session = Depends(get_db)):
    student = _find_student(db, student_id)
    updates = payload.model_dump(exclude_unset=True)

    conflict_filters = []
    if "phone_number" in updates and updates["phone_number"] is not None:
        conflict_filters.append(Student.phone_number == updates["phone_number"])
    if "email" in updates and updates["email"] is not None:
        conflict_filters.append(Student.email == updates["email"])
    if conflict_filters:
        conflict = (
            db.query(Student)
            .filter(Student.id != student.id, or_(*conflict_filters))
            .first()
        )
        if conflict:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another student already uses this phone_number or email.",
            )

    for field, value in updates.items():
        setattr(student, field, value)

    if "backlog_count" in updates:
        if student.backlog_count > 0:
            student.has_active_backlog = True
        elif "has_active_backlog" not in updates:
            student.has_active_backlog = False
    elif updates.get("has_active_backlog") is False:
        student.backlog_count = 0
    elif updates.get("has_active_backlog") is True and student.backlog_count == 0:
        student.backlog_count = 1

    db.commit()
    db.refresh(student)
    return student


@router.delete("/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_student(student_id: str, db: Session = Depends(get_db)):
    student = _find_student(db, student_id)
    db.delete(student)
    db.commit()


@router.get("/{student_id}/eligible-placements", response_model=List[EligibilityMatchOut])
def get_student_eligible_placements(
    student_id: str,
    only_eligible: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    student = _find_student(db, student_id)
    placements = db.query(Placement).order_by(Placement.application_deadline.asc()).all()

    results: List[EligibilityMatchOut] = []
    for placement in placements:
        is_eligible, matched, missing, reasons = evaluate_eligibility(student, placement)
        if only_eligible and not is_eligible:
            continue
        results.append(
            EligibilityMatchOut(
                placement=PlacementOut.model_validate(placement),
                is_eligible=is_eligible,
                matched_skills=matched,
                missing_skills=missing,
                reasons=reasons,
            )
        )
    return results
