"""AI Mock Interview Engine (Module 4) with single-question pacing and scoring."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.mock_interview import MockInterviewSession
from app.models.student import Student
from app.services.gemini_service import GeminiService
from app.services.memory_service import ConversationMemoryManager

ROLE_QUESTION_BANKS: Dict[str, List[Dict[str, Any]]] = {
    "java": [
        {
            "question": "Explain the difference between HashMap and ConcurrentHashMap in Java, and when you would use each.",
            "keywords": ["thread", "lock", "synchronized", "null", "concurrency", "bucket", "segment", "cas"],
        },
        {
            "question": "How do abstraction and interfaces differ in Java, and how do default methods fit into modern Java?",
            "keywords": ["abstract", "interface", "multiple", "inheritance", "default", "implementation", "state"],
        },
        {
            "question": "In Spring Boot, how does dependency injection work and why is constructor injection preferred over field injection?",
            "keywords": ["ioc", "bean", "constructor", "immutable", "test", "final", "autowired", "dependency"],
        },
        {
            "question": "What happens in the JVM memory areas (Heap, Stack, Metaspace) when a new object is created?",
            "keywords": ["heap", "stack", "reference", "garbage", "gc", "metaspace", "class", "thread"],
        },
        {
            "question": "Explain SQL indexing and how B-tree indexes speed up queries while affecting write performance.",
            "keywords": ["index", "btree", "lookup", "read", "write", "insert", "update", "scan"],
        },
    ],
    "python": [
        {
            "question": "How do Python generators and iterators differ from returning a full list, and when should you use yield?",
            "keywords": ["lazy", "memory", "yield", "next", "iterator", "stream", "large"],
        },
        {
            "question": "Explain the Global Interpreter Lock (GIL) in CPython and when asyncio vs multiprocessing is appropriate.",
            "keywords": ["gil", "thread", "cpu", "io", "asyncio", "multiprocessing", "event loop"],
        },
        {
            "question": "How does FastAPI validate request payloads and manage dependency injection across routes?",
            "keywords": ["pydantic", "type", "depends", "validation", "schema", "async", "openapi"],
        },
        {
            "question": "What is the difference between deep copy and shallow copy in Python?",
            "keywords": ["reference", "nested", "mutable", "copy", "deepcopy", "object"],
        },
        {
            "question": "Explain database transactions and ACID properties when handling concurrent API writes.",
            "keywords": ["atomicity", "consistency", "isolation", "durability", "rollback", "commit", "lock"],
        },
    ],
    "full_stack": [
        {
            "question": "Explain how React reconciliation and the virtual DOM work, and why stable keys matter in lists.",
            "keywords": ["virtual", "dom", "diff", "key", "rerender", "state", "component"],
        },
        {
            "question": "What causes CORS errors in browser applications, and how do preflight OPTIONS requests resolve them?",
            "keywords": ["origin", "header", "preflight", "options", "access-control", "browser", "server"],
        },
        {
            "question": "Compare REST APIs with state management strategies on the frontend when handling loading and error states.",
            "keywords": ["http", "status", "cache", "loading", "error", "fetch", "state", "idempotent"],
        },
        {
            "question": "How would you design authentication between a React SPA and a FastAPI backend securely?",
            "keywords": ["jwt", "cookie", "httponly", "token", "refresh", "csrf", "xss", "https"],
        },
        {
            "question": "Explain SQL vs NoSQL trade-offs for an application handling structured user profiles and activity logs.",
            "keywords": ["schema", "join", "acid", "scale", "relational", "document", "query"],
        },
    ],
    "ai_ml": [
        {
            "question": "Explain the bias-variance tradeoff and how regularization (L1/L2) helps prevent overfitting.",
            "keywords": ["overfit", "underfit", "bias", "variance", "l1", "l2", "penalty", "generalize"],
        },
        {
            "question": "Why is accuracy misleading on imbalanced datasets, and when do you prefer Precision, Recall, or F1-score?",
            "keywords": ["imbalance", "false positive", "false negative", "precision", "recall", "f1", "roc"],
        },
        {
            "question": "How does Retrieval-Augmented Generation (RAG) reduce hallucinations compared to pure prompting?",
            "keywords": ["retrieval", "ground", "context", "embedding", "vector", "hallucination", "source"],
        },
        {
            "question": "Explain how gradient descent works and why feature scaling matters for optimization.",
            "keywords": ["gradient", "learning rate", "loss", "converge", "normalize", "scale", "derivative"],
        },
        {
            "question": "How would you evaluate and monitor an ML or LLM feature after deploying it behind an API?",
            "keywords": ["latency", "drift", "eval", "metric", "feedback", "error", "baseline"],
        },
    ],
    "data_analytics": [
        {
            "question": "Explain the difference between WHERE and HAVING clauses in SQL, and give a practical example.",
            "keywords": ["row", "group", "aggregate", "count", "sum", "filter", "group by"],
        },
        {
            "question": "How do window functions like ROW_NUMBER, RANK, and DENSE_RANK differ in SQL?",
            "keywords": ["partition", "order", "tie", "gap", "rank", "over", "aggregate"],
        },
        {
            "question": "How do you handle missing values and outliers before building an analytics dashboard?",
            "keywords": ["null", "impute", "median", "mean", "outlier", "iqr", "clean", "drop"],
        },
        {
            "question": "Compare LEFT JOIN and INNER JOIN, and explain how duplicate keys can inflate aggregated metrics.",
            "keywords": ["left", "inner", "null", "duplicate", "cardinality", "sum", "match"],
        },
        {
            "question": "How would you design an A/B test to measure whether a new placement reminder improves application rates?",
            "keywords": ["control", "treatment", "hypothesis", "p-value", "significance", "sample", "random"],
        },
    ],
    "software_engineering": [
        {
            "question": "How would you detect a cycle in a linked list in O(1) extra space, and what is its time complexity?",
            "keywords": ["fast", "slow", "pointer", "floyd", "o(n)", "o(1)", "meet"],
        },
        {
            "question": "Explain the four pillars of Object-Oriented Programming with a real-world engineering example.",
            "keywords": ["encapsulation", "abstraction", "inheritance", "polymorphism", "class", "interface"],
        },
        {
            "question": "What are DBMS normalization forms (1NF, 2NF, 3NF), and when might denormalization make sense?",
            "keywords": ["redundancy", "dependency", "key", "transitive", "join", "read", "performance"],
        },
        {
            "question": "Compare Stack, Queue, and Hash Table operations with their average and worst-case time complexities.",
            "keywords": ["lifo", "fifo", "o(1)", "o(n)", "collision", "hash", "push", "pop"],
        },
        {
            "question": "Explain the difference between a process and a thread, and how deadlocks can occur.",
            "keywords": ["memory", "shared", "context", "lock", "mutual", "hold", "circular"],
        },
    ],
}


def _normalize_role_key(job_role: str) -> str:
    lower = job_role.lower()
    if "java" in lower:
        return "java"
    if "python" in lower:
        return "python"
    if any(k in lower for k in ["full", "react", "frontend", "web"]):
        return "full_stack"
    if any(k in lower for k in ["ai", "ml", "machine", "data scien"]):
        return "ai_ml"
    if any(k in lower for k in ["data analy", "analyst", "sql", "bi"]):
        return "data_analytics"
    return "software_engineering"


def _clamp_score(value: Any, default: float = 6.0) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        num = default
    return round(max(0.0, min(10.0, num)), 1)


class MockInterviewService:
    """Manages stateful role-based AI mock interviews with per-session memory."""

    def __init__(self, gemini: GeminiService, memory: ConversationMemoryManager) -> None:
        self._gemini = gemini
        self._memory = memory

    async def start_session(
        self,
        *,
        db: Session,
        job_role: str,
        student_id: Optional[str] = None,
        difficulty: str = "Intermediate",
        language: Optional[str] = None,
        max_questions: int = 5,
    ) -> MockInterviewSession:
        student: Optional[Student] = None
        if student_id:
            student = db.query(Student).filter(Student.student_id == student_id).first()
            if not student:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Student '{student_id}' not found.",
                )

        eff_language = language or (student.preferred_language if student else "English")
        session_id = f"mi-{uuid.uuid4().hex[:12]}"

        student_ctx = {
            "student_id": student.student_id if student else None,
            "branch": student.branch if student else None,
            "cgpa": student.cgpa if student else None,
            "skills": list(student.technical_skills) if student else [],
            "job_role": job_role,
            "difficulty": difficulty,
            "language": eff_language,
        }

        self._memory.get_or_create(
            session_id=session_id,
            session_type="mock_interview",
            student_id=student.student_id if student else None,
            student_context=student_ctx,
            metadata={"job_role": job_role, "difficulty": difficulty},
        )

        first_question = await self._generate_next_question(
            session_id=session_id,
            job_role=job_role,
            difficulty=difficulty,
            language=eff_language,
            question_number=1,
            student_ctx=student_ctx,
        )

        self._memory.record_asked_question(session_id, first_question)
        self._memory.append_turn(session_id, "assistant", f"Question 1: {first_question}")

        session_row = MockInterviewSession(
            session_id=session_id,
            student_id=student.student_id if student else None,
            job_role=job_role,
            difficulty=difficulty,
            language=eff_language,
            status="in_progress",
            max_questions=max_questions,
            questions_asked=1,
            current_question=first_question,
            qa_history=[],
            improvement_suggestions=[],
        )
        db.add(session_row)
        db.commit()
        db.refresh(session_row)
        return session_row

    async def submit_answer(
        self,
        *,
        db: Session,
        session_id: str,
        answer: str,
    ) -> Dict[str, Any]:
        session_row = (
            db.query(MockInterviewSession)
            .filter(MockInterviewSession.session_id == session_id)
            .first()
        )
        if not session_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Mock interview session '{session_id}' not found.",
            )
        if session_row.status != "in_progress":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This mock interview session has already ended.",
            )
        if not session_row.current_question:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="All planned interview questions have been answered. Please end the session to view your final summary.",
            )

        # Ensure memory exists (e.g., if process restarted mid-session)
        student_ctx = {"job_role": session_row.job_role, "difficulty": session_row.difficulty}
        mem = self._memory.get_or_create(
            session_id=session_id,
            session_type="mock_interview",
            student_id=session_row.student_id,
            student_context=student_ctx,
        )
        for item in session_row.qa_history or []:
            self._memory.record_asked_question(session_id, item.get("question", ""))
        self._memory.record_asked_question(session_id, session_row.current_question)

        current_q = session_row.current_question
        q_num = len(session_row.qa_history or []) + 1

        evaluation = await self._evaluate_answer(
            session_id=session_id,
            job_role=session_row.job_role,
            language=session_row.language,
            question=current_q,
            answer=answer,
        )

        self._memory.append_turn(session_id, "user", answer)
        self._memory.append_turn(
            session_id,
            "assistant",
            f"Feedback: {evaluation['feedback']} Tip: {evaluation['improvement_tip']}",
        )

        turn_record = {
            "question_number": q_num,
            "question": current_q,
            "answer": answer,
            "technical_knowledge_score": evaluation["technical_knowledge_score"],
            "communication_score": evaluation["communication_score"],
            "answer_quality_score": evaluation["answer_quality_score"],
            "feedback": evaluation["feedback"],
            "improvement_tip": evaluation["improvement_tip"],
        }
        updated_history = list(session_row.qa_history or [])
        updated_history.append(turn_record)
        session_row.qa_history = updated_history

        next_question: Optional[str] = None
        ready_to_finish = len(updated_history) >= session_row.max_questions

        if not ready_to_finish:
            next_question = await self._generate_next_question(
                session_id=session_id,
                job_role=session_row.job_role,
                difficulty=session_row.difficulty,
                language=session_row.language,
                question_number=len(updated_history) + 1,
                student_ctx=mem.student_context,
            )
            self._memory.record_asked_question(session_id, next_question)
            self._memory.append_turn(
                session_id,
                "assistant",
                f"Question {len(updated_history) + 1}: {next_question}",
            )
            session_row.questions_asked = len(updated_history) + 1
            session_row.current_question = next_question
        else:
            session_row.current_question = None

        db.commit()
        db.refresh(session_row)

        return {
            "session_id": session_row.session_id,
            "status": session_row.status,
            "evaluated_turn": turn_record,
            "next_question": next_question,
            "questions_answered": len(updated_history),
            "max_questions": session_row.max_questions,
            "ready_to_finish": ready_to_finish,
            "ai_provider_status": evaluation["provider_status"],
        }

    def get_session(self, db: Session, session_id: str) -> MockInterviewSession:
        session_row = (
            db.query(MockInterviewSession)
            .filter(MockInterviewSession.session_id == session_id)
            .first()
        )
        if not session_row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Mock interview session '{session_id}' not found.",
            )
        return session_row

    def list_sessions(
        self,
        db: Session,
        student_id: Optional[str] = None,
        status_filter: Optional[str] = None,
        limit: int = 50,
    ) -> List[MockInterviewSession]:
        query = db.query(MockInterviewSession)
        if student_id:
            query = query.filter(MockInterviewSession.student_id == student_id)
        if status_filter:
            query = query.filter(MockInterviewSession.status == status_filter)
        return query.order_by(MockInterviewSession.started_at.desc()).limit(limit).all()

    async def end_session(self, db: Session, session_id: str) -> MockInterviewSession:
        session_row = self.get_session(db, session_id)
        if session_row.status == "completed":
            self._memory.clear_session(session_id)
            return session_row

        turns = session_row.qa_history or []
        if turns:
            tech_avg = round(sum(t["technical_knowledge_score"] for t in turns) / len(turns), 1)
            comm_avg = round(sum(t["communication_score"] for t in turns) / len(turns), 1)
            qual_avg = round(sum(t["answer_quality_score"] for t in turns) / len(turns), 1)
            overall = round((tech_avg + comm_avg + qual_avg) / 3.0, 1)
        else:
            tech_avg = comm_avg = qual_avg = overall = 0.0

        summary_data = await self._generate_final_summary(
            session_id=session_id,
            job_role=session_row.job_role,
            language=session_row.language,
            turns=turns,
            tech_avg=tech_avg,
            comm_avg=comm_avg,
            qual_avg=qual_avg,
            overall=overall,
        )

        session_row.technical_knowledge_avg = tech_avg
        session_row.communication_avg = comm_avg
        session_row.answer_quality_avg = qual_avg
        session_row.overall_score = overall
        session_row.final_summary = summary_data["final_summary"]
        session_row.improvement_suggestions = summary_data["improvement_suggestions"]
        session_row.status = "completed"
        session_row.current_question = None
        session_row.ended_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(session_row)

        # Clear conversation memory once the interview session concludes
        self._memory.clear_session(session_id)
        return session_row

    async def _generate_next_question(
        self,
        *,
        session_id: str,
        job_role: str,
        difficulty: str,
        language: str,
        question_number: int,
        student_ctx: Dict[str, Any],
    ) -> str:
        asked = self._memory.get_asked_questions(session_id)
        history = self._memory.get_history_messages(session_id, max_turns=10)

        system_instruction = (
            "You are a technical interviewer conducting a structured one-question-at-a-time mock interview. "
            "Ask exactly ONE clear technical question tailored to the job role and difficulty. "
            "NEVER repeat any previously asked question. Return JSON with key 'question'. "
            f"Use {language}."
        )
        prompt = (
            f"Job Role: {job_role}\n"
            f"Difficulty: {difficulty}\n"
            f"Question Number: {question_number}\n"
            f"Student Context: {json.dumps(student_ctx)}\n"
            f"Previously Asked Questions (DO NOT REPEAT): {json.dumps(asked)}\n"
            "Return JSON: {\"question\": \"...\"}"
        )

        res = await self._gemini.generate_json(
            system_instruction=system_instruction,
            prompt=prompt,
            history=history,
            temperature=0.5,
        )
        if res.ok and res.parsed_json:
            candidate = str(res.parsed_json.get("question") or "").strip()
            if candidate and candidate.lower() not in {q.lower() for q in asked}:
                return candidate

        # Curated non-repeating fallback question bank
        role_key = _normalize_role_key(job_role)
        bank = ROLE_QUESTION_BANKS.get(role_key, ROLE_QUESTION_BANKS["software_engineering"])
        asked_lower = {q.lower() for q in asked}
        for item in bank:
            if item["question"].lower() not in asked_lower:
                return item["question"]

        return (
            f"Describe a challenging technical bug or architecture decision in {job_role} "
            f"(follow-up #{question_number}) and how you resolved it."
        )

    async def _evaluate_answer(
        self,
        *,
        session_id: str,
        job_role: str,
        language: str,
        question: str,
        answer: str,
    ) -> Dict[str, Any]:
        history = self._memory.get_history_messages(session_id, max_turns=8)
        system_instruction = (
            "You are an engineering technical interviewer evaluating a student's answer. "
            "Score each dimension strictly from 0 to 10 (float). "
            "Return ONLY valid JSON with keys: "
            "'technical_knowledge_score', 'communication_score', 'answer_quality_score', "
            "'feedback', 'improvement_tip'. "
            f"Write feedback in {language}."
        )
        prompt = (
            f"Job Role: {job_role}\n"
            f"Interview Question: {question}\n"
            f"Student Answer: {answer}\n"
        )

        res = await self._gemini.generate_json(
            system_instruction=system_instruction,
            prompt=prompt,
            history=history,
            temperature=0.2,
        )
        if res.ok and res.parsed_json:
            data = res.parsed_json
            return {
                "technical_knowledge_score": _clamp_score(data.get("technical_knowledge_score")),
                "communication_score": _clamp_score(data.get("communication_score")),
                "answer_quality_score": _clamp_score(data.get("answer_quality_score")),
                "feedback": str(data.get("feedback") or "Good effort. Cover core concepts and trade-offs clearly."),
                "improvement_tip": str(data.get("improvement_tip") or "Include concrete examples and complexity analysis."),
                "provider_status": f"gemini:{res.model}",
            }

        return self._fallback_evaluate(job_role=job_role, question=question, answer=answer, reason=res.error_code)

    @staticmethod
    def _fallback_evaluate(
        *,
        job_role: str,
        question: str,
        answer: str,
        reason: Optional[str],
    ) -> Dict[str, Any]:
        words = re.findall(r"[a-zA-Z0-9_+#]+", answer.lower())
        word_count = len(words)
        role_key = _normalize_role_key(job_role)

        # Match keywords from matching bank question if present
        expected_kw: List[str] = []
        for item in ROLE_QUESTION_BANKS.get(role_key, []):
            if item["question"].lower() == question.lower():
                expected_kw = item["keywords"]
                break

        matched_kw = [kw for kw in expected_kw if kw in answer.lower()]
        if word_count < 5:
            tech_score, comm_score, qual_score = 3.0, 4.0, 3.0
            feedback = "Your answer is very brief and misses key technical depth."
            tip = "Explain the core mechanism, trade-offs, and a concrete example in 3-5 sentences."
        else:
            kw_ratio = (len(matched_kw) / max(1, len(expected_kw))) if expected_kw else 0.5
            length_bonus = min(3.0, word_count / 15.0)
            tech_score = _clamp_score(4.0 + (kw_ratio * 5.0) + (0.5 if word_count >= 20 else 0.0))
            comm_score = _clamp_score(5.0 + length_bonus)
            qual_score = _clamp_score((tech_score + comm_score) / 2.0)

            missing_kw = [kw for kw in expected_kw if kw not in matched_kw][:3]
            if matched_kw:
                feedback = f"Solid coverage of {', '.join(matched_kw[:3])}. Structure is clear."
            else:
                feedback = "Reasonable explanation, though it can be anchored more strongly in core technical concepts."
            tip = (
                f"Strengthen your answer by explicitly addressing: {', '.join(missing_kw)}."
                if missing_kw
                else "Great foundation — add time/space complexity or production trade-offs to reach a 9+ answer."
            )

        return {
            "technical_knowledge_score": tech_score,
            "communication_score": comm_score,
            "answer_quality_score": qual_score,
            "feedback": feedback,
            "improvement_tip": tip,
            "provider_status": f"fallback:{reason or 'unavailable'}",
        }

    async def _generate_final_summary(
        self,
        *,
        session_id: str,
        job_role: str,
        language: str,
        turns: List[Dict[str, Any]],
        tech_avg: float,
        comm_avg: float,
        qual_avg: float,
        overall: float,
    ) -> Dict[str, Any]:
        if not turns:
            return {
                "final_summary": "Interview ended before any answers were submitted.",
                "improvement_suggestions": ["Complete at least 3-5 interview questions to receive detailed coaching."],
            }

        history = self._memory.get_history_messages(session_id, max_turns=12)
        system_instruction = (
            "Summarize the student's mock interview performance concisely. "
            "Return ONLY valid JSON with keys: 'final_summary' (string) and 'improvement_suggestions' (list of 3 short strings). "
            f"Write in {language}."
        )
        prompt = (
            f"Job Role: {job_role}\n"
            f"Averages (0-10): Technical={tech_avg}, Communication={comm_avg}, Answer Quality={qual_avg}, Overall={overall}\n"
            f"Q&A History: {json.dumps(turns)}"
        )

        res = await self._gemini.generate_json(
            system_instruction=system_instruction,
            prompt=prompt,
            history=history,
            temperature=0.3,
        )
        if res.ok and res.parsed_json:
            summary = str(res.parsed_json.get("final_summary") or "").strip()
            suggestions = res.parsed_json.get("improvement_suggestions")
            if summary and isinstance(suggestions, list) and suggestions:
                return {
                    "final_summary": summary,
                    "improvement_suggestions": [str(s) for s in suggestions[:5]],
                }

        suggestions = [t["improvement_tip"] for t in turns if t.get("improvement_tip")][:3]
        if not suggestions:
            suggestions = [
                f"Revise core fundamentals and trade-offs for {job_role}.",
                "Use structured STAR/example-backed explanations.",
            ]
        return {
            "final_summary": (
                f"Completed {len(turns)} question(s) for {job_role}. "
                f"Overall score: {overall}/10 (Technical: {tech_avg}/10, Communication: {comm_avg}/10, Answer Quality: {qual_avg}/10)."
            ),
            "improvement_suggestions": suggestions,
        }
