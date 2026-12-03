"""Career Guidance & Conversational Placement Engine (Module 3).

Supports multi-turn context awareness, intent classification (casual, placement queries,
career guidance, interview prep, technical questions, general queries), and strict
database grounding so company details and dates are never fabricated.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.placement import Placement
from app.models.student import Student
from app.services.eligibility_service import evaluate_eligibility
from app.services.faq_service import FaqService
from app.services.gemini_service import GeminiService
from app.services.memory_service import ConversationMemoryManager


ROADMAPS: Dict[str, Dict[str, Any]] = {
    "java": {
        "title": "Java Backend & Enterprise Development",
        "core_skills": [
            "Core Java",
            "OOP",
            "Collections & Streams",
            "Spring Boot",
            "REST APIs",
            "SQL / PostgreSQL",
            "DSA",
        ],
        "projects": [
            "Campus Placement Portal REST API with Spring Boot, JWT auth, and PostgreSQL",
            "Distributed Expense Splitter with transactional SQL and unit tests",
        ],
        "interview_focus": [
            "JVM memory model",
            "Multithreading & concurrency",
            "Spring Boot DI/JPA",
            "SQL joins & indexing",
        ],
    },
    "python": {
        "title": "Python Backend & Automation",
        "core_skills": [
            "Python 3",
            "FastAPI / Django",
            "SQLAlchemy",
            "PostgreSQL / SQLite",
            "Asyncio",
            "Pytest",
            "Docker",
        ],
        "projects": [
            "Async Task Queue & Notification API using FastAPI and SQLAlchemy",
            "Automated Resume & Skill Gap Analyzer CLI/API with Pytest coverage",
        ],
        "interview_focus": [
            "Python data model & generators",
            "Asyncio event loop",
            "REST API design",
            "Database normalization",
        ],
    },
    "full_stack": {
        "title": "Full-Stack Web Development",
        "core_skills": [
            "HTML/CSS",
            "JavaScript / TypeScript",
            "React",
            "Node.js or FastAPI",
            "REST APIs",
            "SQL / MongoDB",
            "Git",
        ],
        "projects": [
            "Interactive Student Placement Tracker (React + TypeScript + FastAPI + SQLite/PostgreSQL)",
            "Real-time Interview Prep Board with authentication and pagination",
        ],
        "interview_focus": [
            "React state & rendering lifecycle",
            "Browser networking & CORS",
            "Auth flows",
            "Schema design",
        ],
    },
    "ai_ml": {
        "title": "Artificial Intelligence & Machine Learning",
        "core_skills": [
            "Python",
            "NumPy / Pandas",
            "Scikit-Learn",
            "PyTorch / TensorFlow",
            "SQL",
            "FastAPI",
            "LLM APIs & RAG",
        ],
        "projects": [
            "RAG-based Campus Placement FAQ & Resume Assistant with evaluation metrics",
            "Student Placement Readiness Classifier with explainable feature importance",
        ],
        "interview_focus": [
            "Bias-variance tradeoff",
            "Gradient descent & regularization",
            "Precision/Recall/F1",
            "Prompt grounding & RAG",
        ],
    },
    "data_analytics": {
        "title": "Data Analytics & Business Intelligence",
        "core_skills": [
            "SQL (Window Functions & CTEs)",
            "Python (Pandas)",
            "Excel",
            "Power BI / Tableau",
            "Statistics",
            "Data Cleaning",
        ],
        "projects": [
            "Campus Placement Funnel & Branch-Wise Hiring Dashboard in Power BI + SQL",
            "E-commerce Cohort Retention & Churn Analysis Notebook",
        ],
        "interview_focus": [
            "Complex SQL aggregations",
            "A/B testing & p-values",
            "KPI metric definition",
            "Data storytelling",
        ],
    },
    "software_development": {
        "title": "Software Engineering & Core CS Foundations",
        "core_skills": [
            "C++ / Java / Python",
            "DSA",
            "OOP",
            "DBMS",
            "Operating Systems",
            "Computer Networks",
            "System Design Basics",
        ],
        "projects": [
            "URL Shortener with rate limiting, analytics, and clean modular architecture",
            "In-memory LRU Cache & Thread-Safe Rate Limiter library with benchmarks",
        ],
        "interview_focus": [
            "Time & space complexity",
            "Trees, graphs & dynamic programming",
            "ACID & indexing",
            "Clean modular design",
        ],
    },
}


_GREETING_ONLY = {
    "hi", "hello", "hey", "hi there", "hello there", "good morning",
    "good afternoon", "good evening", "namaste", "namaskar", "hola",
}
_THANKS_WORDS = {"thanks", "thank you", "thankyou", "thanks a lot", "shukriya", "dhanyawad"}
_BYE_WORDS = {"bye", "goodbye", "see you", "see you later", "alvida", "take care"}
_SMALL_TALK_PHRASES = {
    "how are you", "how are you doing", "kaise ho", "aap kaise hain", "who are you", "what is your name",
}

_PLACEMENT_TERMS = {
    "company", "companies", "placement", "placements", "drive", "drives",
    "hiring", "recruit", "recruiting", "eligible", "eligibility", "package",
    "ctc", "salary", "lpa", "deadline", "deadlines", "assessment", "selection",
    "rounds", "campus", "interview date", "coming to college", "aa rahi", "kaun si",
}
_INTERVIEW_TERMS = {
    "interview prep", "mock interview", "prepare for interview", "technical round",
    "hr round", "coding round", "coding test", "interview tips", "resume",
}
_TECHNICAL_TERMS = {
    "hashmap", "concurrenthashmap", "oop", "oops", "polymorphism", "inheritance",
    "encapsulation", "abstraction", "dbms", "normalization", "acid", "index",
    "b-tree", "sql join", "left join", "gil", "asyncio", "virtual dom", "recursion",
    "linked list", "binary search", "dynamic programming", "time complexity",
}
_CAREER_TERMS = {
    "study", "learn", "roadmap", "career", "skill", "skills", "project", "projects",
    "guidance", "suggest", "prepare", "preparation", "padhna", "seekhna", "kya karu",
}


def resolve_roadmap_key(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ["ai", "ml", "machine learning", "deep learning", "data scientist", "llm", "nlp"]):
        return "ai_ml"
    if any(k in lower for k in ["data analy", "power bi", "tableau", "analytics"]):
        return "data_analytics"
    if any(k in lower for k in ["full stack", "full-stack", "react", "frontend", "next.js", "node", "web dev"]):
        return "full_stack"
    if "java" in lower or "spring" in lower:
        return "java"
    if "python" in lower or "fastapi" in lower or "django" in lower:
        return "python"
    return "software_development"


def _clean_text(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s+/#.-]", " ", text.lower()).split())


def classify_intent(
    question: str,
    state: Dict[str, Any],
    known_companies: List[str],
) -> str:
    """Classify the user's message into one of 6 conversational intents."""
    cleaned = _clean_text(question)
    words = cleaned.split()

    if cleaned in _GREETING_ONLY or cleaned in _THANKS_WORDS or cleaned in _BYE_WORDS:
        return "casual"
    if any(phrase in cleaned for phrase in _SMALL_TALK_PHRASES) and len(words) <= 7:
        return "casual"

    # Explicit company mention or placement keywords
    if any(comp.lower() in cleaned for comp in known_companies):
        return "placement_query"
    if any(term in cleaned for term in _PLACEMENT_TERMS):
        return "placement_query"

    # Short follow-up answers while in an active career_guidance dialogue (unless explicitly asking "what is / explain")
    is_tech_question = any(q in cleaned for q in ["what is", "explain", "difference", "how does", "why does"])
    if state.get("active_intent") == "career_guidance" and len(words) <= 8 and not is_tech_question:
        return "career_guidance"

    if any(term in cleaned for term in _TECHNICAL_TERMS):
        return "technical_question"

    if any(term in cleaned for term in _INTERVIEW_TERMS):
        return "interview_prep"

    if any(term in cleaned for term in _CAREER_TERMS):
        return "career_guidance"

    if any(tok in cleaned for tok in ["java", "python", "c++", "software", "full stack", "data", "basics", "collections", "oop"]):
        return "career_guidance"

    return "general_query"


def _extract_dialogue_updates(question: str, prev_state: Dict[str, Any]) -> Dict[str, Any]:
    """Extract incremental user preferences (track, language, proficiency) from conversational turns."""
    lower = question.lower()
    updates: Dict[str, Any] = {}

    if any(k in lower for k in ["software", "sde", "backend", "coding", "development"]):
        updates["target_area"] = "Software Development"
    elif any(k in lower for k in ["ai", "ml", "machine learning", "deep learning"]):
        updates["target_area"] = "AI & Machine Learning"
    elif any(k in lower for k in ["data analy", "analytics", "power bi"]):
        updates["target_area"] = "Data Analytics"
    elif any(k in lower for k in ["full stack", "full-stack", "web", "frontend"]):
        updates["target_area"] = "Full-Stack Development"

    if re.search(r"\bjava\b", lower):
        updates["chosen_language"] = "Java"
    elif re.search(r"\bpython\b", lower):
        updates["chosen_language"] = "Python"
    elif "c++" in lower or "cpp" in lower:
        updates["chosen_language"] = "C++"

    if any(k in lower for k in ["basics", "beginner", "just started", "still learning", "starting", "new to"]):
        updates["skill_level"] = "beginner"
    elif any(k in lower for k in ["oop", "collections", "intermediate", "comfortable", "know both", "projects"]):
        updates["skill_level"] = "intermediate"
    elif any(k in lower for k in ["advanced", "system design", "spring boot", "microservices"]):
        updates["skill_level"] = "advanced"

    if not prev_state.get("target_area") and updates.get("chosen_language"):
        updates["target_area"] = "Software Development"

    return updates


class CareerGuidanceService:
    """Provides intelligent, multi-turn, DB-grounded career and placement conversations."""

    def __init__(
        self,
        gemini: GeminiService,
        faq_service: FaqService,
        memory: ConversationMemoryManager,
    ) -> None:
        self._gemini = gemini
        self._faq = faq_service
        self._memory = memory

    def get_roadmaps(self, track: Optional[str] = None) -> Dict[str, Any]:
        if track:
            key = resolve_roadmap_key(track) if track not in ROADMAPS else track
            return {key: ROADMAPS[key]}
        return dict(ROADMAPS)

    def _retrieve_placement_context(
        self,
        *,
        db: Session,
        question: str,
        student: Optional[Student],
        eff_branch: str,
        eff_cgpa: float,
        eff_skills: List[str],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
        """Query all relevant placement drives from SQLite with exact eligibility & schedule details."""
        all_drives = (
            db.query(Placement)
            .order_by(Placement.application_deadline.asc())
            .all()
        )
        q_lower = question.lower()

        named_drives: List[Placement] = []
        for d in all_drives:
            company_first = d.company_name.split()[0].lower()
            if (
                d.company_name.lower() in q_lower
                or d.drive_code.lower() in q_lower
                or (len(company_first) >= 4 and company_first in q_lower)
            ):
                named_drives.append(d)

        # Detect if user asked about an external/unlisted company (e.g., "Am I eligible for Google?")
        unlisted_company_hint: Optional[str] = None
        if not named_drives:
            for probe in ["google", "amazon", "microsoft", "meta", "netflix", "tcs", "infosys", "wipro", "accenture", "flipkart"]:
                if re.search(rf"\b{probe}\b", q_lower):
                    unlisted_company_hint = probe.title()
                    break

        open_drives = [d for d in all_drives if d.status != "Closed"]
        target_drives = named_drives if named_drives else open_drives

        eligible_list: List[Dict[str, Any]] = []
        all_formatted: List[Dict[str, Any]] = []

        for drive in target_drives:
            if student is not None:
                is_elig, matched_sk, missing_sk, reasons = evaluate_eligibility(student, drive)
            else:
                branch_ok = not drive.eligible_branches or eff_branch in [b.upper() for b in drive.eligible_branches]
                cgpa_ok = eff_cgpa >= drive.min_cgpa
                is_elig = (drive.status != "Closed") and branch_ok and cgpa_ok
                skill_set = {s.lower() for s in eff_skills}
                matched_sk = [s for s in drive.required_skills if s.lower() in skill_set]
                missing_sk = [s for s in drive.required_skills if s.lower() not in skill_set]
                reasons = ["Meets branch and CGPA criteria."] if is_elig else ["Does not meet branch or CGPA criteria."]

            record = {
                "drive_code": drive.drive_code,
                "company_name": drive.company_name,
                "job_role": drive.job_role,
                "salary_package": drive.salary_package,
                "job_location": drive.job_location,
                "min_cgpa": drive.min_cgpa,
                "max_backlogs_allowed": drive.max_backlogs_allowed,
                "eligible_branches": drive.eligible_branches,
                "eligibility_criteria": drive.eligibility_criteria,
                "required_skills": drive.required_skills,
                "application_deadline": drive.application_deadline.isoformat(),
                "assessment_date": drive.assessment_date.isoformat() if drive.assessment_date else None,
                "interview_date": drive.interview_date.isoformat() if drive.interview_date else None,
                "selection_process": drive.selection_process,
                "status": drive.status,
                "is_eligible_for_profile": is_elig,
                "matched_skills": matched_sk,
                "missing_skills": missing_sk,
                "eligibility_reasons": reasons,
            }
            all_formatted.append(record)
            if is_elig:
                eligible_list.append(record)

        return all_formatted, eligible_list, unlisted_company_hint

    async def advise(
        self,
        *,
        db: Session,
        question: str,
        student_id: Optional[str] = None,
        branch: Optional[str] = None,
        cgpa: Optional[float] = None,
        skills: Optional[List[str]] = None,
        interests: Optional[List[str]] = None,
        preferred_role: Optional[str] = None,
        language: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        student: Optional[Student] = None
        if student_id:
            student = db.query(Student).filter(Student.student_id == student_id).first()
            if not student:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Student '{student_id}' not found.",
                )

        eff_branch = (branch or (student.branch if student else "CSE")).upper()
        eff_cgpa = cgpa if cgpa is not None else (student.cgpa if student else 7.5)
        eff_skills = skills if skills is not None else (list(student.technical_skills) if student else [])
        eff_role = preferred_role or (student.preferred_job_role if student else "Software Engineer")
        eff_language = language or (student.preferred_language if student else "English")
        eff_interests = interests or []

        # 1. Maintain per-session conversation memory
        active_session_id = session_id or f"cg-{uuid.uuid4().hex[:12]}"
        student_ctx = {
            "student_id": student.student_id if student else None,
            "full_name": student.full_name if student else "Engineering Student",
            "branch": eff_branch,
            "cgpa": eff_cgpa,
            "skills": eff_skills,
            "preferred_role": eff_role,
            "interests": eff_interests,
            "language": eff_language,
        }
        self._memory.get_or_create(
            session_id=active_session_id,
            session_type="career_guidance",
            student_id=student.student_id if student else None,
            student_context=student_ctx,
        )

        history = self._memory.get_history_messages(active_session_id, max_turns=12)
        prev_state = self._memory.get_state(active_session_id)

        # 2. Classify intent & update dialogue state
        known_companies = [row[0] for row in db.query(Placement.company_name).all()]
        intent = classify_intent(question, prev_state, known_companies)
        state_updates = _extract_dialogue_updates(question, prev_state)
        state_updates["active_intent"] = intent
        dialogue_state = self._memory.update_state(active_session_id, **state_updates)

        # 3. Dynamic DB placement & FAQ retrieval
        all_drives, eligible_drives, unlisted_company = self._retrieve_placement_context(
            db=db,
            question=question,
            student=student,
            eff_branch=eff_branch,
            eff_cgpa=eff_cgpa,
            eff_skills=eff_skills,
        )

        faq_matches = (
            self._faq.retrieve(query=question, top_k=2)
            if intent in {"placement_query", "interview_prep", "general_query"}
            else []
        )
        faq_context = [{"q": f.question, "a": f.answer_en} for f in faq_matches]

        chosen_track_text = " ".join(
            filter(
                None,
                [
                    dialogue_state.get("chosen_language"),
                    dialogue_state.get("target_area"),
                    eff_role if intent != "career_guidance" or not dialogue_state.get("target_area") else None,
                    " ".join(eff_interests),
                    question,
                ],
            )
        )
        roadmap_key = resolve_roadmap_key(chosen_track_text)
        roadmap = ROADMAPS[roadmap_key]
        existing_lower = {s.lower() for s in eff_skills}
        recommended_skills = [s for s in roadmap["core_skills"] if s.lower() not in existing_lower]

        # 4. Build intent-specific prompt (prevents dumping roadmaps on every message)
        system_instruction = (
            "You are CareerConnect AI, a warm, empathetic, intelligent bilingual placement assistant for engineering students.\n"
            "CORE CONVERSATIONAL STYLE:\n"
            "- Sound like a helpful human mentor speaking naturally in 2 to 4 concise sentences.\n"
            "- Understand the full conversation history. Never restart, never repeat questions already answered, and never dump an entire roadmap unless explicitly asked.\n"
            "- For broad questions like 'What should I study?', ask ONE short clarifying follow-up question first (e.g., target area -> primary language -> current comfort level) and guide gradually.\n"
            "- For casual greetings or thanks, reply warmly without forcing career advice.\n"
            "- For placement/company queries, answer directly from the supplied database records (company name, role, package, CGPA cutoff, branches, deadlines, assessment/interview dates, selection process). NEVER invent any company, package, or date.\n"
            "- If a requested company is not in the database, clearly state that it is not listed in the current campus placement database.\n"
            "- Avoid markdown tables, bullet lists, or robotic phrasing so replies sound natural when spoken aloud.\n"
            f"Reply naturally in {eff_language}."
        )

        prompt_sections = [
            f"DETECTED INTENT: {intent}",
            f"CONVERSATION STATE SO FAR: {json.dumps(dialogue_state, ensure_ascii=False)}",
        ]
        if student is not None:
            prompt_sections.append(f"VERIFIED STUDENT PROFILE: {json.dumps(student_ctx, ensure_ascii=False)}")

        if intent == "placement_query":
            if unlisted_company:
                prompt_sections.append(
                    f"NOTICE: '{unlisted_company}' was NOT found in the campus placement database. Inform the user clearly."
                )
            prompt_sections.append(
                f"DATABASE PLACEMENT DRIVES (FICTIONAL DEMO DATA): {json.dumps(all_drives[:8], ensure_ascii=False)}"
            )
        elif intent in {"career_guidance", "interview_prep"}:
            # Only share focused roadmap context if user already narrowed down their area/language or explicitly asked
            if "roadmap" in question.lower() or dialogue_state.get("skill_level") or dialogue_state.get("chosen_language"):
                prompt_sections.append(f"RELEVANT TRACK DETAILS: {json.dumps(roadmap, ensure_ascii=False)}")
                prompt_sections.append(f"SUGGESTED NEXT SKILLS: {json.dumps(recommended_skills[:4], ensure_ascii=False)}")
            if intent == "interview_prep":
                prompt_sections.append(f"ELIGIBLE DRIVES COUNT: {len(eligible_drives)}")

        if faq_context:
            prompt_sections.append(f"RETRIEVED FAQS: {json.dumps(faq_context, ensure_ascii=False)}")

        prompt_sections.append(f"CURRENT USER MESSAGE: {question}")
        prompt = "\n\n".join(prompt_sections)

        gemini_res = await self._gemini.generate_text(
            system_instruction=system_instruction,
            prompt=prompt,
            history=history,
            temperature=0.45,
        )

        if gemini_res.ok:
            advice_text = gemini_res.text.strip()
            provider_status = f"gemini:{gemini_res.model}"
        else:
            advice_text = self._build_fallback_advice(
                intent=intent,
                question=question,
                language=eff_language,
                student=student,
                student_name=student_ctx["full_name"],
                dialogue_state=dialogue_state,
                all_drives=all_drives,
                eligible_drives=eligible_drives,
                unlisted_company=unlisted_company,
                roadmap=roadmap,
                recommended_skills=recommended_skills,
                faq_matches=faq_matches,
            )
            provider_status = f"fallback:{gemini_res.error_code or 'unavailable'}"

        self._memory.append_turn(active_session_id, "user", question)
        self._memory.append_turn(active_session_id, "assistant", advice_text)

        return {
            "session_id": active_session_id,
            "student_id": student.student_id if student else None,
            "language": eff_language,
            "intent": intent,
            "advice": advice_text,
            "recommended_roadmap": {"track": roadmap_key, **roadmap},
            "recommended_skills_to_learn": recommended_skills,
            "recommended_projects": roadmap["projects"],
            "eligible_placements": eligible_drives[:5],
            "retrieved_faqs": [
                {"id": item.id, "category": item.category, "question": item.question, "score": item.score}
                for item in faq_matches
            ],
            "ai_provider_status": provider_status,
        }

    @staticmethod
    def _build_fallback_advice(
        *,
        intent: str,
        question: str,
        language: str,
        student: Optional[Student],
        student_name: str,
        dialogue_state: Dict[str, Any],
        all_drives: List[Dict[str, Any]],
        eligible_drives: List[Dict[str, Any]],
        unlisted_company: Optional[str],
        roadmap: Dict[str, Any],
        recommended_skills: List[str],
        faq_matches: List[Any],
    ) -> str:
        q_clean = _clean_text(question)
        is_hindi = language.lower() in {"hindi", "hinglish"}

        # 1. Casual small talk
        if intent == "casual":
            if any(w in q_clean for w in _BYE_WORDS):
                return (
                    "Alvida! Aapse baat karke achha laga. Placements ke liye best wishes!"
                    if is_hindi
                    else "Goodbye! It was great talking with you. Best of luck with your preparation!"
                )
            if any(w in q_clean for w in _THANKS_WORDS):
                return (
                    "Aapka swagat hai! Kya main kisi aur cheez mein madad kar sakti hoon?"
                    if is_hindi
                    else "You're very welcome! Is there anything else you'd like help with?"
                )
            if any(p in q_clean for p in ["how are you", "kaise ho", "aap kaise"]):
                return (
                    "Main bilkul theek hoon, shukriya! Aap kaise hain, aur aaj main aapki kya madad kar sakti hoon?"
                    if is_hindi
                    else "I'm doing great, thank you for asking! How are you doing today?"
                )
            return (
                "Namaste! CareerConnect AI mein aapka swagat hai. Aaj aap placement drives, career, ya interview prep mein se kis par baat karna chahenge?"
                if is_hindi
                else "Hello! It's great to connect with you. What would you like help with today?"
            )

        # 2. Dynamic placement / company queries from SQLite
        if intent == "placement_query":
            if unlisted_company:
                return (
                    f"Abhi hamare college placement database mein {unlisted_company} ki koi active drive darj nahi hai. Lekin aap ApexNova Systems ya VortexAI Labs jaisi listed drives ke baare mein pooch sakte hain."
                    if is_hindi
                    else f"{unlisted_company} is not currently listed in our campus placement database. Would you like me to share the companies that are currently open in our database?"
                )

            if not all_drives:
                return (
                    "Filhaal database mein koi open placement drive uplabdh nahi hai."
                    if is_hindi
                    else "There are currently no open placement drives listed in the database."
                )

            # Specific company or single drive asked
            if len(all_drives) == 1 or any(d["company_name"].split()[0].lower() in q_clean for d in all_drives):
                d = all_drives[0]
                if "package" in q_clean or "ctc" in q_clean or "salary" in q_clean:
                    return (
                        f"{d['company_name']} mein {d['job_role']} role ke liye package {d['salary_package']} hai aur job location {d['job_location']} hai. Kya aap iski eligibility criteria jaanna chahenge?"
                        if is_hindi
                        else f"{d['company_name']} is offering {d['salary_package']} for the {d['job_role']} role in {d['job_location']}. Would you like to check the eligibility criteria or selection rounds?"
                    )
                if "eligib" in q_clean or "cgpa" in q_clean or "branch" in q_clean:
                    elig_note = (
                        ("Aapki profile is drive ke liye eligible hai." if d["is_eligible_for_profile"] else f"Aapki profile abhi eligible nahi hai: {' '.join(d['eligibility_reasons'])}")
                        if student is not None
                        else ""
                    )
                    if is_hindi:
                        return f"{d['company_name']} ke liye criteria hai: {d['eligibility_criteria']} {elig_note}".strip()
                    return f"For {d['company_name']} ({d['job_role']}), the requirement is: {d['eligibility_criteria']} {elig_note}".strip()

                dates = f"Application deadline {d['application_deadline']}"
                if d.get("assessment_date"):
                    dates += f", assessment {d['assessment_date']}"
                if d.get("interview_date"):
                    dates += f", interview {d['interview_date']}"
                rounds = ", ".join(d.get("selection_process") or [])
                if is_hindi:
                    return f"{d['company_name']} {d['job_role']} ({d['salary_package']}) ke liye hiring kar rahi hai. {dates}. Selection rounds: {rounds}."
                return f"{d['company_name']} is hiring for {d['job_role']} at {d['salary_package']} ({d['job_location']}). {dates}. Selection rounds include {rounds}. Want me to check your eligibility?"

            # Overview of upcoming/open drives
            sample = all_drives[:3]
            summary = "; ".join(
                f"{d['company_name']} ({d['job_role']}, {d['salary_package']}, deadline {d['application_deadline']})"
                for d in sample
            )
            if is_hindi:
                return f"Database mein abhi {len(all_drives)} open ya upcoming drives hain, jaise {summary}. Aap kis company ki detail aur eligibility jaanna chahenge?"
            return f"There are {len(all_drives)} open and upcoming drives in our database, starting with {summary}. Which company would you like details or eligibility criteria for?"

        # 3. Conversational Career Guidance (gradual, progressive questions)
        if intent == "career_guidance":
            target = dialogue_state.get("target_area")
            lang_choice = dialogue_state.get("chosen_language")
            level = dialogue_state.get("skill_level")

            if not target and not lang_choice:
                return (
                    "Chaliye saath mein decide karte hain! Abhi aap kis role ya field ki tayaari kar rahe hain—jaise software development, AI/ML, ya data analytics?"
                    if is_hindi
                    else "Let's figure that out together! What are you currently preparing for—software development, full-stack, AI/ML, or data analytics?"
                )

            if target == "Software Development" and not lang_choice:
                return (
                    "Bahut badhiya! Aap Java, Python, ya C++ mein se kis language mein zyada comfortable hain?"
                    if is_hindi
                    else "Nice! Are you more comfortable with Java, Python, or C++?"
                )

            if lang_choice == "Java" and not level:
                return (
                    "Great! Java mein aap abhi kis level par hain—kya aapko OOP aur Collections aate hain, ya aap abhi basics seekh rahe hain?"
                    if is_hindi
                    else "Great! How comfortable are you with Java? Do you know OOP and Collections, or are you still learning the basics?"
                )

            if lang_choice and not level:
                return (
                    f"Achha choice hai! {lang_choice} mein aapka current level kya hai—basics, intermediate projects, ya interview DSA practice?"
                    if is_hindi
                    else f"Good choice! Where are you right now with {lang_choice}—learning the basics, building projects, or practising DSA for interviews?"
                )

            if level == "beginner":
                next_focus = ", ".join(roadmap["core_skills"][:2])
                return (
                    f"Perfect, basics se shuru karna bilkul sahi hai. Agle 1-2 weeks ke liye sirf {next_focus} par focus karein aur chhote practice programs banayein. Kya main ek simple practice plan suggest karun?"
                    if is_hindi
                    else f"That's a great place to start. For the next week or two, focus just on {next_focus} with small hands-on exercises before moving to frameworks. Would you like a starter project idea?"
                )

            skills_text = ", ".join(recommended_skills[:2]) if recommended_skills else ", ".join(roadmap["core_skills"][:2])
            return (
                f"Aapke level ke hisab se agla best step {skills_text} strengthen karna aur ek solid project ({roadmap['projects'][0]}) banana hai. Kya aap is par mock interview questions practice karna chahenge?"
                if is_hindi
                else f"Since you already have a foundation, a great next step is sharpening {skills_text} and building a focused project like '{roadmap['projects'][0]}'. Would you like interview questions on this track?"
            )

        # 4. Interview prep / technical / general queries
        if faq_matches:
            top = faq_matches[0]
            return top.answer_hi if is_hindi else top.answer_en

        if intent == "interview_prep":
            return (
                "Interview prep ke liye apni core language, DSA ke basic patterns (arrays, strings, hashing), aur 1-2 resume projects achhe se revise karein. Kya hum ek quick mock question se shuru karein?"
                if is_hindi
                else "For interview prep, focus on revising your core language, common DSA patterns like arrays and hashing, and explaining your top project clearly. Would you like to try one quick practice question?"
            )

        return (
            "Main aapki placement drives, eligibility, career direction, ya mock interview questions mein madad kar sakti hoon. Aap abhi kis par baat karna chahenge?"
            if is_hindi
            else "I can help with campus placement drives, eligibility checks, career planning, or mock interview practice. What would you like to focus on first?"
        )
