# CareerConnect AI — Technical Submission Report

**Project:** CareerConnect AI — Bilingual Campus Placement & Career Guidance Voice Assistant  
**Stack:** React 19 (Vite/Tailwind) · FastAPI · Google Gemini (`google-genai`) · Sarvam AI (STT/TTS) · Twilio Programmable Voice · PostgreSQL / SQLite  
**Test & Verification Scope:** All automated unit, telephony orchestration, and concurrent load tests pass against mocked Twilio/Sarvam/Gemini transports on isolated local databases (`0` real PSTN calls placed). Live PSTN carrier verification and live production billing measurements remain **Pending**.

---

## 1. Executive Summary & System Architecture

CareerConnect AI automates high-volume campus placement outreach and student career mentoring over phone calls and web chat in **English, Hindi, and Hinglish**. Administrators manage student records, placement drives, outbound calling campaigns, call analytics, and conversation transcripts from a React Admin Dashboard, while students interact either by calling a Twilio Programmable Voice number or receiving consent-verified outbound placement notification calls.

![CareerConnect AI System Architecture](./architecture_diagram.svg)

| Layer | Component | Responsibility | Deployment / Mode |
| --- | --- | --- | --- |
| **Frontend** | React Admin Dashboard | KPI analytics, student/drive CRUD, campaign launcher, call logs, transcripts, voice UI | Static SPA (Vercel / Vite build) |
| **Backend Core** | FastAPI Orchestrator | REST `/api/v1` routes, `CallSessionService`, `CampaignManager`, `CareerGuidanceService` | Render Python web service |
| **Telephony** | Twilio Programmable Voice | PSTN call termination, TwiML `<Gather>`/`<Play>`/`<Say>`, `/status` webhooks, HMAC-SHA1 check | Twilio SDK (Simulated in tests; live PSTN **Pending**) |
| **Speech AI** | Sarvam AI (`saarika`/`bulbul`) | Bilingual EN / HI / Hinglish STT & WAV TTS synthesis (`8 kHz` / `16 kHz` codec support) | Async `httpx` + `edge-tts` / Polly fallback |
| **LLM Reasoning** | Google Gemini API | Context-aware career mentoring, mock interview Q&A, language-matched replies | `google-genai` SDK + rule-based fallback |
| **Persistence** | SQLAlchemy ORM | `students` (32), `placement_drives` (12), `call_logs`, `campaigns`, `campaign_recipients` | PostgreSQL (prod) / SQLite (local dev) |

---

## 2. Bilingual Voice Workflow (Inbound & Outbound)

Every call passes through `CallSessionService` (`backend/app/services/call_session_service.py`) to guarantee database grounding, language consistency, and full observability:

1. **Call Initiation & Caller Verification:**
   - **Inbound (`POST /api/v1/twilio/inbound`):** Looks up caller phone (`From`) against registered `students`. Matched callers receive a personalized greeting referencing verified records; unknown callers (`student_id = null`) receive general career guidance without exposing private student data.
   - **Outbound (`POST /api/v1/twilio/outbound/call`):** Verifies `student_consent` (`call_consent=True`) and fetches target drive details from the database before invoking Twilio REST `calls.create`.
2. **Audio Capture & Language Routing (`POST /api/v1/twilio/turn/{call_id}`):**
   - Accepts Twilio `SpeechResult`, `Digits`, or `RecordingUrl` (transcribed via `SarvamSTTService` with automatic `en-IN` / `hi-IN` detection and timeout/retry handling).
   - Tracks explicit language switch requests (*"Hindi mein"*, *"English"*), Hinglish cues, and Devanagari input per session.
3. **Database-Grounded AI Generation:**
   - `CareerGuidanceService` retrieves verified placement eligibility (`CGPA`, `backlogs`, `branch`, `CTC`, `drive_code`) from SQLAlchemy and strictly constrains Gemini system instructions so company names, packages, eligibility rules, and dates are **never invented**.
   - Interactive conversation prompts ask brief diagnostic follow-up questions before outputting tailored Java, Python, Full Stack, AI/ML, or Data Analytics roadmaps.
4. **Speech Synthesis & Webhook Loop:**
   - Responses are synthesized via `SarvamTTSService` -> served securely from `/api/v1/audio/{filename}` inside TwiML `<Play>`, with `edge-tts` and Twilio `<Say>` (`Polly.Joanna-Neural` / `Polly.Aditi`) fallbacks.
5. **Lifecycle Telemetry (`POST /api/v1/twilio/status`):**
   - Persists final `status`, `duration_seconds`, full turn-by-turn JSON `transcript`, `outcome`, error details, and per-stage processing latencies (`STT`, `Gemini`, `TTS`, total turn ms). Representative synthetic dialogues are documented in [`docs/mock_call_transcripts.md`](./mock_call_transcripts.md).

---

## 3. Measured Performance & Load-Test Results

Two local load-testing benchmarks were executed against live Uvicorn + FastAPI processes on isolated temporary SQLite databases (with external Twilio, Sarvam, and Gemini network calls mocked/local-fallback so backend bottlenecks are isolated cleanly).

### 3.1 Python 3 Simultaneous Call Workflows Test (`three_call_workflows_load_test.py`)

Executed **3 simultaneous call workflows concurrently** per wave across **5 waves** (**15 complete multi-step call workflows**, **60 total HTTP requests**):

| Metric | Measured Result (`docs/three_call_load_test_report.md`) |
| --- | --- |
| Peak Simultaneous Call Workflows | **3** |
| Total Workflows / HTTP Requests | **15 workflows** / **60 requests** |
| Workflow & HTTP Success Rate | **100.00%** (15/15 workflows, 60/60 HTTP requests, **0 failures**) |
| Total Elapsed Time | **1.308 s** |
| Throughput | **11.47 workflows/s** · **45.88 HTTP req/s** |
| Aggregate HTTP Latency (Min / Avg / P50 / P95 / Max) | **9.66 / 60.99 / 59.44 / 105.46 / 128.92 ms** |

| Concurrent Workflow Type | Runs | Failures | Avg Total (ms) | P50 (ms) | P95 (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Workflow A: Inbound English (Verified) | 5 | 0 | 227.17 | 234.12 | 276.27 | 276.27 |
| Workflow B: Inbound Hindi/Hinglish | 5 | 0 | 244.46 | 240.32 | 273.40 | 273.40 |
| Workflow C: Outbound Drive Notification | 5 | 0 | 260.66 | 251.61 | 296.24 | 296.24 |

### 3.2 Locust 25-User API Stress Test (`docs/load_test_report.md`)

- **Command:** `locust -f load_testing/inbound_load_test.py --headless -u 25 -r 5 -t 15s`
- **Measured Results:** **51 requests**, **0 failures (0.0%)**, **15.99 req/s**, **Median 64 ms**, **Average 105.49 ms**, **P95 460 ms**, **Max 487.53 ms**. Write-heavy webhook endpoints (`POST /twilio/inbound` median `140 ms`) exhibited higher latency than read/FAQ routes (`POST /faqs/query` median `19 ms`) due to single-file SQLite write locking.

### 3.3 Live Cloud & PSTN Latency Status

| Measurement Target | Status | Notes |
| --- | --- | --- |
| Local FastAPI / SQLite Orchestration (3 concurrent calls) | **Verified** | `59.44 ms` P50 HTTP / `~244 ms` avg multi-step call workflow |
| Local Multi-Endpoint Locust Stress (25 users) | **Verified** | `64 ms` median, `0%` errors |
| Live Sarvam AI + Gemini + Twilio PSTN End-to-End Turn Latency | **Pending** | Real PSTN calls & live cloud key benchmarks not yet executed (`<= 1.5–2.5 s` target per conversational turn using async HTTP pooling) |

---

## 4. Scalability Plan

To scale beyond single-node local testing (3–25 simulated users) to **100+ simultaneous campus placement calls**:

1. **Database Tier (SQLite -> Managed PostgreSQL + PgBouncer):** Removes SQLite single-writer lock contention observed during webhook writes (`140 ms` vs `19 ms` reads) and supports concurrent worker commits cleanly. Already configured via `DATABASE_URL` with `psycopg` driver support.
2. **Distributed Session & Rate-Limit Store (In-Memory -> Redis):** `ConversationMemoryManager` and campaign token buckets (`CampaignManager`) currently live in Python process memory. Moving session turns and rate-limit tokens to Redis enables multi-replica stateless FastAPI scaling behind a load balancer.
3. **Decoupled Worker Pool:** Isolate `CampaignManager.run_campaign_worker` into dedicated background worker containers consuming queued recipient jobs with configurable `outbound_max_concurrency` and per-minute carrier rate caps.
4. **Media & Audio Caching:** Reuse deterministic TTS greetings (e.g., standard drive announcements) by hashing normalized prompt text + voice parameters so repeated campaign openings hit local/object cache with zero TTS API latency.

---

## 5. Failure Handling & Recovery Matrix

| Failure Mode | Implemented Mitigation | Verified Behavior |
| --- | --- | --- |
| **Gemini Timeout / Rate Limit / Missing Key** | `GeminiService` retry wrapper + `CareerGuidanceService` deterministic DB-grounded fallback | Calls & `/career-guidance/ask` return `200 OK` grounded guidance without dropping caller |
| **Sarvam STT/TTS API Failure or Timeout** | Bounded timeouts + retry loop; fallback to Twilio `SpeechResult` (STT) and `edge-tts` / Twilio Polly `<Say>` (TTS) | Audio prompts still play to caller cleanly |
| **Twilio Outbound API Failure / Timeout** | Non-retryable error classification (e.g., invalid number `21211` stops immediately); transient errors (`TIMEOUT`, `503`, `30008`) trigger exponential backoff up to `max_retries` | Simulated timeout recovered on retry #1; exhausted retries recorded in `/campaigns/{id}/retries` & `/calls` |
| **Duplicate Outbound Calls** | Campaign `idempotency_key` + database `UniqueConstraint(campaign_id, student_id)` + `/students` duplicate filter | Prevents double-dialing the same student within a campaign |
| **Caller Silence / Unclear Input** | `/twilio/silence/{call_id}` re-prompts clearly in session language before graceful `<Hangup>` | Tested cleanly without orphan active sessions |

---

## 6. Compliance, Security & Privacy

- **Consent Enforcement:** Every student record carries `call_consent` (`bool`). Campaign creation (`create_campaign`), recipient addition (`add_campaign_recipients`), and outbound dialing block non-consenting students automatically.
- **Unverified Caller Data Isolation:** Inbound callers whose phone numbers do not match a student profile (`student_id = null`) never receive private CGPA, backlog, or student-specific eligibility details.
- **Webhook Authenticity:** When `TWILIO_VALIDATE_WEBHOOKS=true`, `TwilioService.validate_webhook` verifies `X-Twilio-Signature` using HMAC-SHA1 and rejects spoofed requests with `HTTP 403`.
- **Credential Hygiene & Admin Auth:** Gemini, Sarvam, and Twilio secrets remain strictly server-side (`.env`); sensitive admin endpoints enforce optional `X-Admin-API-Key` header verification when `ADMIN_API_KEY` is configured.
- **Hallucination Guardrails:** Prompts explicitly forbid fabricating companies, salaries, eligibility thresholds, or placement dates outside SQL query context.

---

## 7. Estimated Operating Costs & Cost Per Call (Illustrative Framework)

> **Important Note:** Actual production invoices and live carrier CDR billing depend on active Twilio trunk region, negotiated Sarvam tier, and Gemini usage volume and are currently **Pending** live deployment metering. The table below documents the transparent **unit-cost formula** for budgeting a typical **2-minute bilingual placement call (~6 conversational turns, ~60 s caller speech + ~450 AI output characters)**:

| Cost Component | Billing Basis | Live Measured Cost | Illustrative Estimation Formula (2-min Call) |
| --- | --- | --- | --- |
| **Twilio Programmable Voice (PSTN)** | Per-minute inbound/outbound voice + DID number rental | **Pending** | `2 min × regional Twilio rate` (dominant variable cost in voice AI; typically US\$0.01–\$0.04/min depending on India local vs US toll PSTN termination) |
| **Sarvam AI STT + TTS** | Speech audio seconds + synthesized characters (`edge-tts`/Polly fallback = \$0) | **Pending** | Approx. `60 s STT audio + ~450 TTS chars` per 2-min call; cached drive greetings reduce campaign TTS cost per recipient |
| **Google Gemini (`gemini-2.5-flash`)** | Input + output tokens per conversational turn | **Pending** | `~6 turns × (~600 input + ~120 output tokens)` ≈ ~4.3k tokens/call (sub-cent per call under standard Flash token pricing) |
| **Hosting (Vercel + Render + Managed Postgres)** | Fixed monthly tier amortized across call volume | **Pending** | Free/Starter tiers (\$0–\$20/mo dev); amortized cost drops linearly as monthly call count increases |

**Cost Optimization Levers Already Built:**
1. **Consent & Deduplication Filtering** eliminates wasted PSTN minutes on opted-out or duplicate recipients.
2. **TwiML `SpeechResult` + Cached Opening Audio** avoids redundant STT/TTS API invocations where Twilio built-in speech capture or pre-generated campaign announcements suffice.
3. **Rule-Based FAQ Short-Circuit** answers standard eligibility/registration FAQs without consuming extra LLM tokens on trivial turns.
