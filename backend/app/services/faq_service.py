"""FAQ knowledge-base loader, retriever, and grounded Q&A service."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.config import DATA_DIR
from app.models.placement import Placement
from app.services.gemini_service import GeminiService

_STOPWORDS = {
    "a", "an", "the", "is", "are", "am", "was", "were", "be", "to", "of", "in",
    "on", "for", "with", "and", "or", "how", "what", "when", "where", "which",
    "can", "i", "my", "me", "do", "does", "should", "about", "please", "tell",
}


@dataclass
class FaqMatch:
    id: str
    category: str
    question: str
    answer_en: str
    answer_hi: str
    score: float


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOPWORDS}


class FaqService:
    """Retrieves relevant placement FAQs from data/faqs.json before AI synthesis."""

    def __init__(self, faq_path: Optional[Path] = None) -> None:
        self._path = faq_path or (DATA_DIR / "faqs.json")
        self._faqs: List[Dict] = []
        self.reload()

    def reload(self) -> None:
        if self._path.exists():
            self._faqs = json.loads(self._path.read_text(encoding="utf-8"))
        else:
            self._faqs = []

    def list_faqs(self, category: Optional[str] = None) -> List[Dict]:
        if not category:
            return list(self._faqs)
        cat = category.strip().lower()
        return [item for item in self._faqs if item.get("category", "").lower() == cat]

    def retrieve(
        self,
        query: str,
        category: Optional[str] = None,
        top_k: int = 3,
    ) -> List[FaqMatch]:
        """Score FAQs using token overlap on question, keywords, category, and answer."""
        query_tokens = _tokenize(query)
        candidates = self.list_faqs(category=category)
        scored: List[FaqMatch] = []

        for item in candidates:
            q_tokens = _tokenize(item.get("question", ""))
            kw_tokens = {k.lower() for k in item.get("keywords", [])}
            cat_tokens = _tokenize(item.get("category", "").replace("_", " "))
            ans_tokens = _tokenize(item.get("answer_en", ""))

            kw_hits = len(query_tokens & kw_tokens)
            q_hits = len(query_tokens & q_tokens)
            cat_hits = len(query_tokens & cat_tokens)
            ans_hits = len(query_tokens & ans_tokens)

            # Substring check for multi-word keywords (e.g., "coding test", "full stack")
            lower_q = query.lower()
            phrase_hits = sum(1 for kw in kw_tokens if " " in kw and kw in lower_q)

            score = (kw_hits * 3.0) + (phrase_hits * 3.5) + (q_hits * 2.0) + (cat_hits * 2.5) + (ans_hits * 0.5)
            if score > 0 or not query_tokens:
                scored.append(
                    FaqMatch(
                        id=item["id"],
                        category=item["category"],
                        question=item["question"],
                        answer_en=item["answer_en"],
                        answer_hi=item.get("answer_hi", item["answer_en"]),
                        score=round(score, 2),
                    )
                )

        scored.sort(key=lambda m: m.score, reverse=True)
        return scored[:top_k]

    async def answer_query(
        self,
        *,
        query: str,
        language: str,
        category: Optional[str],
        db: Session,
        gemini: GeminiService,
    ) -> Dict:
        """Retrieve matching FAQs + live assessment schedules, then refine with Gemini or fallback."""
        matches = self.retrieve(query=query, category=category, top_k=3)

        # Ground assessment schedule / eligibility queries with real DB records (never invent dates)
        schedule_keywords = {"schedule", "assessment", "test", "deadline", "interview", "date", "drive", "company"}
        upcoming_drives: List[Dict] = []
        if _tokenize(query) & schedule_keywords or (category or "").lower() == "assessment_schedules":
            drives = (
                db.query(Placement)
                .filter(Placement.status != "Closed")
                .order_by(Placement.application_deadline.asc())
                .limit(5)
                .all()
            )
            upcoming_drives = [
                {
                    "drive_code": d.drive_code,
                    "company_name": d.company_name,
                    "job_role": d.job_role,
                    "min_cgpa": d.min_cgpa,
                    "application_deadline": d.application_deadline.isoformat(),
                    "assessment_date": d.assessment_date.isoformat() if d.assessment_date else None,
                    "interview_date": d.interview_date.isoformat() if d.interview_date else None,
                }
                for d in drives
            ]

        is_hindi = language.lower() in {"hindi", "hinglish"}
        if not matches:
            fallback_answer = (
                "Kripya placement registration, eligibility, interview prep, assessment schedules, resume submission, ya placement policies ke baare mein poochein."
                if is_hindi
                else "I could not find an exact FAQ match. Please ask about placement registration, eligibility criteria, interview preparation, assessment schedules, resume submission, or placement policies."
            )
            return {
                "query": query,
                "language": language,
                "answer": fallback_answer,
                "matched_faqs": [],
                "upcoming_drives": upcoming_drives,
                "ai_provider_status": "no_match",
            }

        faq_context = "\n".join(
            f"- [{m.category}] Q: {m.question} | EN: {m.answer_en} | HI: {m.answer_hi}"
            for m in matches
        )
        drives_context = json.dumps(upcoming_drives, indent=2) if upcoming_drives else "None requested."

        system_instruction = (
            "You are CareerConnect AI's Placement FAQ Assistant for engineering students. "
            "Answer concisely using ONLY the retrieved FAQ entries and database placement records below. "
            "Never invent company names, eligibility criteria, or dates. "
            f"Reply in {language}."
        )
        prompt = (
            f"Student Question: {query}\n\n"
            f"Retrieved FAQs:\n{faq_context}\n\n"
            f"Database Placement Schedules (Fictional Demo Data):\n{drives_context}"
        )

        gemini_res = await gemini.generate_text(
            system_instruction=system_instruction,
            prompt=prompt,
            temperature=0.2,
        )

        if gemini_res.ok:
            answer = gemini_res.text
            provider_status = f"gemini:{gemini_res.model}"
        else:
            top = matches[0]
            answer = top.answer_hi if is_hindi else top.answer_en
            if upcoming_drives:
                drive_lines = "; ".join(
                    f"{d['company_name']} ({d['drive_code']}): deadline {d['application_deadline']}"
                    + (f", assessment {d['assessment_date']}" if d["assessment_date"] else "")
                    for d in upcoming_drives[:3]
                )
                answer = f"{answer} Upcoming drives in database: {drive_lines}."
            provider_status = f"fallback:{gemini_res.error_code or 'unavailable'}"

        return {
            "query": query,
            "language": language,
            "answer": answer,
            "matched_faqs": [
                {
                    "id": m.id,
                    "category": m.category,
                    "question": m.question,
                    "answer_en": m.answer_en,
                    "answer_hi": m.answer_hi,
                    "score": m.score,
                }
                for m in matches
            ],
            "upcoming_drives": upcoming_drives,
            "ai_provider_status": provider_status,
        }


_faq_singleton: Optional[FaqService] = None


def get_faq_service() -> FaqService:
    global _faq_singleton
    if _faq_singleton is None:
        _faq_singleton = FaqService()
    return _faq_singleton
