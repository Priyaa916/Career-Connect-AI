# CareerConnect AI – System Architecture

## High-Level Architecture

```mermaid
flowchart TB
    subgraph Clients["Users & Telephony"]
        PHONE["Engineering Student Phone (PSTN)"]
        ADMIN["Admin Browser (React + Vite Dashboard)"]
    end

    subgraph Telephony["Twilio Programmable Voice"]
        TW_IN["Inbound Webhook / Media Stream"]
        TW_OUT["Outbound Call REST API & Status Callbacks"]
    end

    subgraph Backend["FastAPI Application (Python)"]
        API["REST & Webhook Routers (/api/v1/*)"]
        CALL_ORCH["CallSessionService (Verification, Turn Loop, Fallbacks)"]
        GUIDANCE["CareerGuidanceService & FaqService"]
        INTERVIEW["MockInterviewService"]
        MEMORY["ConversationMemoryManager"]
        WORKERS["CampaignManager Async Worker Pool (+ Optional Celery)"]
    end

    subgraph Providers["AI & Speech Providers"]
        GEMINI["Google Gemini API (google-genai)"]
        SARVAM_STT["Sarvam AI STT (saaras:v4)"]
        SARVAM_TTS["Sarvam AI TTS (bulbul:v3)"]
    end

    subgraph Data["Persistence"]
        DB["SQLite (Local) / PostgreSQL (Production)"]
        FILES["data/ (students.csv, placements.json, faqs.json) & audio_cache/"]
    end

    PHONE <-->|Voice Audio| TW_IN
    TW_OUT -->|Calls & TwiML| PHONE
    TW_IN -->|POST /inbound, /turn, /silence, /status & WS| API
    ADMIN -->|HTTPS JSON & Audio| API

    API --> CALL_ORCH
    API --> GUIDANCE
    API --> INTERVIEW
    API --> WORKERS

    CALL_ORCH --> MEMORY
    CALL_ORCH --> GUIDANCE
    CALL_ORCH --> INTERVIEW
    CALL_ORCH --> SARVAM_STT
    CALL_ORCH --> SARVAM_TTS
    CALL_ORCH --> TW_OUT

    GUIDANCE --> GEMINI
    INTERVIEW --> GEMINI
    GUIDANCE --> DB
    INTERVIEW --> DB
    CALL_ORCH --> DB
    WORKERS --> CALL_ORCH
    WORKERS --> DB
```

---

## Core Architectural Decisions

1. **Strict Grounding Against Hallucinations:** Placement eligibility, company names, packages, deadlines, assessment dates, and interview dates are always queried live from SQLite (`placements` & `students`) and `data/faqs.json` before invoking Gemini.
2. **Bilingual Voice Choice:** English telephone calls default to Twilio's gentle female American English neural voice (`Polly.Joanna-Neural`, `en-US`) for naturalness, while Hindi and Hinglish conversations use **Sarvam AI** (`saaras:v4` STT + `bulbul:v3` TTS) for authentic Indian pronunciation and code-mixing. Both can be customized via `.env`.
3. **Resilient Degradation:** Every external provider (`GeminiService`, `SarvamSTTService`, `SarvamTTSService`, `TwilioService`) enforces timeouts, bounded retries, secret redaction, and deterministic fallback responses so callers never face crashes or dead air.
4. **Full Traceability:** Every call generates an internal `call_id`, links `twilio_call_sid`, `student_id`, `campaign_id`, timestamps, per-stage latencies (`stt_latency_ms`, `gemini_latency_ms`, `tts_latency_ms`, `total_processing_ms`), transcripts, outcomes, and retry history.
