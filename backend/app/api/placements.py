"""CRUD and eligibility APIs for Module 2 (Placement Management)."""

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.placement import Placement
from app.models.student import Student
from app.schemas.placement import (
    PlacementCreate,
    PlacementListResponse,
    PlacementOut,
    PlacementUpdate,
)
from app.schemas.student import StudentOut
from app.services.eligibility_service import evaluate_eligibility

router = APIRouter(prefix="/placements", tags=["Placements"])


def _find_placement(db: Session, identifier: str) -> Placement:
    query = db.query(Placement)
    if identifier.isdigit():
        placement = query.filter(or_(Placement.drive_code == identifier, Placement.id == int(identifier))).first()
    else:
        placement = query.filter(Placement.drive_code == identifier).first()

    if not placement:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Placement '{identifier}' not found.")
    return placement


@router.get("", response_model=PlacementListResponse)
def list_placements(
    q: Optional[str] = Query(default=None, description="Search by drive code, company, role, or location"),
    drive_status: Optional[str] = Query(default=None, alias="status"),
    branch: Optional[str] = Query(default=None, description="Filter drives open to this branch"),
    student_cgpa: Optional[float] = Query(default=None, ge=0.0, le=10.0, description="Drives where min_cgpa <= student_cgpa"),
    upcoming_only: bool = Query(default=False, description="Only drives with application_deadline >= today"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(Placement)

    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Placement.drive_code.ilike(pattern),
                Placement.company_name.ilike(pattern),
                Placement.job_role.ilike(pattern),
                Placement.job_location.ilike(pattern),
            )
        )
    if drive_status:
        query = query.filter(Placement.status.ilike(drive_status.strip()))
    if student_cgpa is not None:
        query = query.filter(Placement.min_cgpa <= student_cgpa)
    if upcoming_only:
        query = query.filter(Placement.application_deadline >= date.today())

    all_matching = query.order_by(Placement.application_deadline.asc()).all()
    if branch:
        target_branch = branch.strip().upper()
        all_matching = [
            p for p in all_matching if not p.eligible_branches or target_branch in [b.upper() for b in p.eligible_branches]
        ]

    total = len(all_matching)
    items = all_matching[skip : skip + limit]
    return PlacementListResponse(total=total, skip=skip, limit=limit, items=items)


@router.post("", response_model=PlacementOut, status_code=status.HTTP_201_CREATED)
def create_placement(payload: PlacementCreate, db: Session = Depends(get_db)):
    existing = db.query(Placement).filter(Placement.drive_code == payload.drive_code).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Placement drive '{payload.drive_code}' already exists.",
        )

    placement = Placement(**payload.model_dump())
    db.add(placement)
    db.commit()
    db.refresh(placement)
    return placement


@router.get("/{drive_identifier}", response_model=PlacementOut)
def get_placement(drive_identifier: str, db: Session = Depends(get_db)):
    return _find_placement(db, drive_identifier)


@router.patch("/{drive_identifier}", response_model=PlacementOut)
def update_placement(drive_identifier: str, payload: PlacementUpdate, db: Session = Depends(get_db)):
    placement = _find_placement(db, drive_identifier)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(placement, field, value)
    db.commit()
    db.refresh(placement)
    return placement


@router.delete("/{drive_identifier}", status_code=status.HTTP_204_NO_CONTENT)
def delete_placement(drive_identifier: str, db: Session = Depends(get_db)):
    placement = _find_placement(db, drive_identifier)
    db.delete(placement)
    db.commit()


@router.get("/{drive_identifier}/eligible-students", response_model=List[StudentOut])
def get_eligible_students(
    drive_identifier: str,
    consent_only: bool = Query(default=False, description="Only students who consented to automated calls"),
    db: Session = Depends(get_db),
):
    placement = _find_placement(db, drive_identifier)
    query = db.query(Student)
    if consent_only:
        query = query.filter(Student.call_consent.is_(True))

    students = query.order_by(Student.cgpa.desc()).all()
    eligible: List[Student] = []
    for student in students:
        is_eligible, _, _, _ = evaluate_eligibility(student, placement)
        if is_eligible:
            eligible.append(student)
    return eligible
