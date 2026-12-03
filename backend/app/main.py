"""FastAPI application entrypoint for CareerConnect AI."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    call_history,
    campaigns,
    career_guidance,
    faqs,
    health,
    mock_interviews,
    placements,
    students,
    twilio_voice,
    voice,
)
from app.core.config import get_settings
from app.database.seed import seed_database
from app.database.session import SessionLocal, init_db


def create_app(seed_on_startup: bool = True) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def app_lifespan(_app: FastAPI):
        scheduler_task = None
        if seed_on_startup:
            init_db()
            with SessionLocal() as db:
                seed_database(db)

            async def _scheduled_campaign_loop():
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

                def _build_call_svc() -> CallSessionService:
                    mem = get_memory_manager()
                    gem = get_gemini_service()
                    return CallSessionService(
                        twilio_service=get_twilio_service(),
                        stt_service=get_sarvam_stt_service(),
                        tts_service=get_sarvam_tts_service(),
                        guidance_service=CareerGuidanceService(
                            gemini=gem, faq_service=get_faq_service(), memory=mem
                        ),
                        mock_interview_service=MockInterviewService(gemini=gem, memory=mem),
                        memory=mem,
                    )

                manager = get_campaign_manager()
                while True:
                    try:
                        with SessionLocal() as db:
                            manager.dispatch_due_scheduled_campaigns(
                                db=db,
                                call_service_factory=_build_call_svc,
                                session_factory=SessionLocal,
                            )
                    except Exception:  # noqa: BLE001
                        pass
                    await asyncio.sleep(15)

            scheduler_task = asyncio.create_task(_scheduled_campaign_loop())

        try:
            yield
        finally:
            if scheduler_task is not None:
                scheduler_task.cancel()
                try:
                    await scheduler_task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(
        title="CareerConnect AI API",
        description="Bilingual AI Placement and Career Assistant (Voice + Admin API)",
        version="0.1.0",
        lifespan=app_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, prefix=settings.api_v1_prefix)
    app.include_router(students.router, prefix=settings.api_v1_prefix)
    app.include_router(placements.router, prefix=settings.api_v1_prefix)
    app.include_router(career_guidance.router, prefix=settings.api_v1_prefix)
    app.include_router(faqs.router, prefix=settings.api_v1_prefix)
    app.include_router(mock_interviews.router, prefix=settings.api_v1_prefix)
    app.include_router(voice.router, prefix=settings.api_v1_prefix)
    app.include_router(twilio_voice.router, prefix=settings.api_v1_prefix)
    app.include_router(call_history.router, prefix=settings.api_v1_prefix)
    app.include_router(campaigns.router, prefix=settings.api_v1_prefix)

    @app.get("/")
    def root():
        return {
            "service": settings.app_name,
            "phase": "Phase 7 - Production-Ready CareerConnect AI (Voice + Campaigns + Admin API)",
            "docs": "/docs",
            "health": f"{settings.api_v1_prefix}/health",
        }

    return app


app = create_app()
