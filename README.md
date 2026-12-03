# CareerConnect AI – Bilingual AI Placement & Career Assistant

CareerConnect AI is an AI-powered placement guidance, mock interview, and voice-calling assistant for engineering students, built incrementally with **FastAPI**, **SQLAlchemy + SQLite**, and **Google Gemini API**.

> **Demonstration Data Notice:** All seeded student records (`data/students.csv`) and campus placement drives (`data/placements.json`) are strictly **fictional demonstration data** using fictional/test contact details.

---

## Implemented Phases

- **Phase 1 (Complete):** Project architecture, SQLite database & ORM models, 32 fictional students + 12 fictional placement drives, Student & Placement CRUD APIs, CSV import, and eligibility matching.
- **Phase 2 (Complete):**
  - **Google Gemini Integration** (`google-genai` SDK) with environment-based configuration, timeouts, retries, rate-limit handling, and safe fallback when unconfigured or unavailable.
  - **Career Guidance Engine** with personalized roadmaps (Java, Python, Full Stack, AI/ML, Data Analytics, Software Development), project recommendations, and strict database placement grounding.
  - **FAQ Retrieval** over placement registration, eligibility criteria, interview preparation, assessment schedules, resume submission, and placement policies.
  - **AI Mock Interview Engine** with one-question-at-a-time flow, 3-axis scoring (technical knowledge, communication, answer quality), feedback, final summary, and improvement suggestions.
  - **Per-Session Conversation Memory** isolated per session ID with automatic cleanup when sessions end.
- **Phase 3 (Complete):**
  - **Sarvam AI Integration** (`saaras:v4` STT & `bulbul:v3` TTS) with `SARVAM_API_KEY` stored securely in backend `.env`, retries, timeouts, and error sanitization.
  - **Bilingual Speech Pipeline:** `Audio → Sarvam STT → Language Detection (English/Hindi/Hinglish) → Gemini Career Guidance + FAQ/Placement DB + Session Memory → Sarvam TTS → Playable WAV + Text Fallback`.
  - **Voice APIs:** `/api/v1/voice/stt`, `/api/v1/voice/tts`, `/api/v1/voice/converse`, `/api/v1/voice/audio/{audio_id}`, and `/api/v1/voice/health` (documented in [docs/voice_pipeline.md](docs/voice_pipeline.md)).
- **Phase 4 (Complete):**
  - **Twilio Programmable Voice** (`twilio` SDK) with `X-Twilio-Signature` webhook validation, `CallLog` persistence, and `PUBLIC_BASE_URL` support for `ngrok` / Render.
  - **Inbound Calling:** Caller lookup by phone number, identity verification before disclosing private student records, general career guidance for unknown callers, silence & callback handling, and voice mock interviews.
  - **Outbound Calling:** Consent-checked (`call_consent=true`) personalized placement notifications with live two-way `<Gather>` Q&A and status callbacks (`/api/v1/twilio/status`).
  - **Real-Time Audio Integration:** Connects Sarvam AI TTS (`<Play>` WAV URL with `<Say>` fallback), Sarvam STT (`RecordingUrl` & Media Streams WebSocket), and Gemini Career Guidance.
- **Phase 5 (Complete):**
  - **Call History & Traceability:** Full call logging (STT/Gemini/TTS/total latency, stage timestamps, transcripts, outcomes, retries) with searchable, paginated `/api/v1/calls` APIs.
  - **Outbound Campaign Engine:** Drive-based & CSV campaign creation, eligibility + consent preview, `idempotency_key` + DB `UNIQUE (campaign_id, student_id)` deduplication, start/pause/resume/cancel lifecycle, and retry history tracking.
  - **Concurrent Worker Pool & Failure Recovery:** Async worker pool (`OUTBOUND_MAX_CONCURRENCY=5` configurable), sliding-window rate limiter, exponential-backoff retry queue, optional `ADMIN_API_KEY` protection, and bilingual fallbacks ([docs/campaign_workflow.md](docs/campaign_workflow.md), [docs/failure_handling.md](docs/failure_handling.md), [docs/database_schema.md](docs/database_schema.md)).
- **Phase 6 (Complete):**
  - **React + Vite Admin Dashboard** (`frontend/`): Overview KPIs, Voice Assistant (browser American English `en-US` + Sarvam Hindi/Hinglish playback), Student Management (with individual outbound call trigger & eligibility check), Placement Drives, Outbound Campaigns (scheduling, CSV upload, eligibility preview, live stats & retries), Call Logs (filters, transcript bubbles, latency breakdown), Mock Interviews, Analytics (Recharts), and System Health.
- **Phase 7 (Complete):**
  - **Load Testing:** Locust load-test suite in [load_testing/inbound_load_test.py](load_testing/inbound_load_test.py) + observed benchmark report in [docs/load_test_report.md](docs/load_test_report.md).
  - **Scalability & Deployment:** Render Blueprint ([render.yaml](render.yaml)), [backend/Dockerfile](backend/Dockerfile), optional Redis + Celery worker ([backend/app/workers/celery_app.py](backend/app/workers/celery_app.py)), [docs/architecture.md](docs/architecture.md), [docs/scaling.md](docs/scaling.md), and [docs/deployment_and_testing.md](docs/deployment_and_testing.md).

---

## Quick Setup (Windows PowerShell)

### 1. Configure Environment Variables
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI
Copy-Item .env.example .env
```
Edit `.env` and optionally set your Google Gemini and Sarvam AI API keys:
```dotenv
GEMINI_API_KEY=your_google_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash

SARVAM_API_KEY=your_sarvam_api_subscription_key_here
SARVAM_STT_MODEL=saaras:v4
SARVAM_TTS_MODEL=bulbul:v3
SARVAM_TTS_SPEAKER_EN=kavya
SARVAM_TTS_SPEAKER_HI=shubh

TWILIO_ACCOUNT_SID=your_twilio_account_sid
TWILIO_AUTH_TOKEN=your_twilio_auth_token
TWILIO_PHONE_NUMBER=+1XXXXXXXXXX
TWILIO_VALIDATE_WEBHOOKS=true
PUBLIC_BASE_URL=https://your-ngrok-domain.ngrok-free.app
```

### Local Twilio Webhook Testing with ngrok (Phase 4)
1. Start the FastAPI server on port `8000`.
2. Start an HTTPS tunnel: `ngrok http 8000`
3. Set `PUBLIC_BASE_URL` in `.env` to the `https://...ngrok-free.app` URL and restart FastAPI.
4. In the Twilio Console, configure your phone number's **Voice Webhook (A Call Comes In)** as `HTTP POST` to `https://<your-ngrok-domain>/api/v1/twilio/inbound`.
> If `GEMINI_API_KEY` is omitted, CareerConnect AI gracefully falls back to deterministic database-grounded guidance, FAQ answers, and rubric-based mock interview scoring without crashing. Never expose `.env` or API keys in frontend code or version control.

### 2. Install Backend Dependencies
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
*(For Phase 1–2 only, the core packages + `google-genai` + `pytest` are required; Twilio and Locust are used in Phases 4 and 7.)*

### 3. Seed Database & Run Backend Server
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\backend

# Optional manual seed (also runs automatically on FastAPI startup)
.\.venv\Scripts\python.exe -m app.database.seed

# Start FastAPI server (interactive docs at http://127.0.0.1:8000/docs)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

# Run automated tests (30 tests, no paid API calls required)
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\backend
.\.venv\Scripts\python.exe -m pytest -v

# Start Frontend Dashboard (http://localhost:5173)
cd C:\Users\HP\.gemini\antigravity\scratch\CareerConnect-AI\frontend
npm install
npm run dev
```

### 5. Documentation Index
- [Architecture Overview](docs/architecture.md)
- [Scaling to 10,000 Outbound / 1,000 Inbound](docs/scaling.md)
- [Database Schema](docs/database_schema.md)
- [Voice Pipeline](docs/voice_pipeline.md)
- [Outbound Campaign Workflow](docs/campaign_workflow.md)
- [Failure Handling & Fallbacks](docs/failure_handling.md)
- [Deployment & Testing Guide](docs/deployment_and_testing.md)
- [Locust Load Test Report](docs/load_test_report.md)

---

## Key API Endpoints (Phases 1 & 2)

| Group | Endpoints |
| --- | --- |
| **Health** | `GET /api/v1/health` |
| **Students** | `GET /api/v1/students`, `POST /api/v1/students`, `POST /api/v1/students/import-csv`, `GET/PATCH/DELETE /api/v1/students/{student_id}`, `GET /api/v1/students/{student_id}/eligible-placements` |
| **Placements** | `GET /api/v1/placements`, `POST /api/v1/placements`, `GET/PATCH/DELETE /api/v1/placements/{drive_id}`, `GET /api/v1/placements/{drive_id}/eligible-students` |
| **Career Guidance** | `GET /api/v1/career-guidance/roadmaps`, `POST /api/v1/career-guidance/ask`, `DELETE /api/v1/career-guidance/sessions/{session_id}` |
| **FAQs** | `GET /api/v1/faqs`, `POST /api/v1/faqs/query` |
| **Mock Interviews** | `GET /api/v1/mock-interviews`, `POST /api/v1/mock-interviews/start`, `POST /api/v1/mock-interviews/{session_id}/answer`, `GET /api/v1/mock-interviews/{session_id}`, `POST /api/v1/mock-interviews/{session_id}/end` |
| **Voice (Sarvam AI)** | `GET /api/v1/voice/health`, `POST /api/v1/voice/stt`, `POST /api/v1/voice/tts`, `POST /api/v1/voice/converse`, `GET /api/v1/voice/audio/{audio_id}` |
| **Twilio Voice** | `GET /api/v1/twilio/health`, `POST /api/v1/twilio/outbound/call`, `POST /api/v1/twilio/outbound/twiml/{call_id}`, `POST /api/v1/twilio/inbound`, `POST /api/v1/twilio/turn/{call_id}`, `POST /api/v1/twilio/silence/{call_id}`, `POST /api/v1/twilio/status`, `GET /api/v1/twilio/calls`, `WS /api/v1/twilio/media-stream/{call_id}` |
| **Call History** | `GET /api/v1/calls`, `GET /api/v1/calls/summary`, `GET /api/v1/calls/{call_id}`, `GET /api/v1/calls/{call_id}/transcript`, `GET /api/v1/calls/{call_id}/retries` |
| **Outbound Campaigns** | `GET /api/v1/campaigns/worker-health`, `POST /api/v1/campaigns/preview-eligible`, `POST /api/v1/campaigns`, `POST /api/v1/campaigns/upload-csv`, `GET /api/v1/campaigns`, `GET /api/v1/campaigns/{campaign_id}`, `GET /api/v1/campaigns/{campaign_id}/stats`, `GET /api/v1/campaigns/{campaign_id}/retries`, `POST /api/v1/campaigns/{campaign_id}/{start,pause,resume,cancel}` |
#   C a r e e r - C o n n e c t - A I  
 