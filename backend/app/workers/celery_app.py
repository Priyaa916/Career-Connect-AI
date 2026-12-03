"""Optional Redis + Celery distributed worker integration for production scale (Phase 7).

Local development uses the built-in asyncio CampaignManager worker pool with zero external
broker dependency. When scaling horizontally with Redis + Celery, run:
    celery -A app.workers.celery_app.celery_app worker --loglevel=info --concurrency=10
"""

from __future__ import annotations

import asyncio
from typing import Optional

from app.core.config import get_settings

try:
    from celery import Celery
except ImportError:  # pragma: no cover - optional production dependency
    Celery = None  # type: ignore[assignment]


def create_celery_app() -> Optional["Celery"]:
    settings = get_settings()
    broker = (settings.celery_broker_url or settings.redis_url or "").strip()
    if Celery is None or not broker:
        return None

    app = Celery(
        "careerconnect_ai",
        broker=broker,
        backend=settings.redis_url.strip() or broker,
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        timezone="UTC",
        enable_utc=True,
    )
    return app


celery_app = create_celery_app()

if celery_app is not None:  # pragma: no cover - active when Celery + Redis are configured

    @celery_app.task(name="careerconnect.run_campaign", bind=True, max_retries=3)
    def run_campaign_task(self, campaign_id: str) -> dict:
        from app.database.session import SessionLocal
        from app.services.call_session_service import CallSessionService
        from app.services.career_guidance_service import CareerGuidanceService
        from app.services.faq_service import get_faq_service
        from app.services.gemini_service import get_gemini_service
        from app.services.memory_service import get_memory_manager
        from app.services.mock_interview_service import MockInterviewService
        from app.services.twilio_service import get_twilio_service
        from app.voice.sarvam_stt import get_sarvam_stt_service
        from app.voice.sarvam_tts import get_sarvam_tts_service
        from app.workers.campaign_worker import get_campaign_manager

        def _build_call_service() -> CallSessionService:
            memory = get_memory_manager()
            gemini = get_gemini_service()
            return CallSessionService(
                twilio_service=get_twilio_service(),
                stt_service=get_sarvam_stt_service(),
                tts_service=get_sarvam_tts_service(),
                guidance_service=CareerGuidanceService(
                    gemini=gemini,
                    faq_service=get_faq_service(),
                    memory=memory,
                ),
                mock_interview_service=MockInterviewService(gemini=gemini, memory=memory),
                memory=memory,
            )

        manager = get_campaign_manager()
        asyncio.run(
            manager.run_campaign_worker(
                campaign_id=campaign_id,
                call_service_factory=_build_call_service,
                session_factory=SessionLocal,
            )
        )
        return {"campaign_id": campaign_id, "dispatched": True}
