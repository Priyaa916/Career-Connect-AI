"""Shared eligibility evaluation logic between students and placement drives."""

from typing import List, Tuple

from app.models.placement import Placement
from app.models.student import Student


def evaluate_eligibility(
    student: Student, placement: Placement
) -> Tuple[bool, List[str], List[str], List[str]]:
    """Evaluate a student's eligibility against a placement drive.

    Returns:
        (is_eligible, matched_skills, missing_skills, reasons)
    """
    reasons: List[str] = []
    is_eligible = True

    if placement.status == "Closed":
        is_eligible = False
        reasons.append("Placement drive is closed.")

    if student.cgpa < placement.min_cgpa:
        is_eligible = False
        reasons.append(f"CGPA {student.cgpa:.2f} is below minimum {placement.min_cgpa:.2f}.")

    if student.backlog_count > placement.max_backlogs_allowed:
        is_eligible = False
        reasons.append(
            f"Backlog count ({student.backlog_count}) exceeds allowed maximum ({placement.max_backlogs_allowed})."
        )

    eligible_branches = {b.upper() for b in (placement.eligible_branches or [])}
    if eligible_branches and student.branch.upper() not in eligible_branches:
        is_eligible = False
        reasons.append(
            f"Branch {student.branch} is not in eligible branches ({', '.join(sorted(eligible_branches))})."
        )

    student_skills_lower = {s.lower(): s for s in (student.technical_skills or [])}
    matched_skills: List[str] = []
    missing_skills: List[str] = []

    for req in placement.required_skills or []:
        if req.lower() in student_skills_lower:
            matched_skills.append(req)
        else:
            missing_skills.append(req)

    if is_eligible:
        reasons.append("Meets CGPA, branch, and backlog criteria.")

    return is_eligible, matched_skills, missing_skills, reasons
