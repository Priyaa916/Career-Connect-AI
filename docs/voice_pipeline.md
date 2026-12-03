# Voice Pipeline Architecture (Phase 3 – Sarvam AI Bilingual Voice)

## Overview

Phase 3 adds multilingual Speech-to-Text (STT), language detection, and Text-to-Speech (TTS) using **Sarvam AI** (`saaras:v4` and `bulbul:v3`) integrated with CareerConnect AI's existing Gemini Career Guidance Engine, FAQ Knowledge Base, SQLite Placement Database, and per-session Conversation Memory.

> **Scope Note:** Phase 3 provides the HTTP audio/voice processing pipeline (`/api/v1/voice/*`). Telephony calling (Twilio Programmable Voice inbound/outbound PSTN calls) is deferred to Phase 4.

---

## End-to-End Voice Turn Pipeline

```mermaid
flowchart LR
    A["User Audio (.wav/.mp3/.ogg/.webm)"] --> B["Local Validation (size & format)"]
    B -->|Valid| C["Sarvam STT (saaras:v4, POST /speech-to-text)"]
    B -->|Invalid/Empty| ERR1["HTTP 400 (No External API Call)"]
    C -->|Transcript + lang| D["Language Detector (English / Hindi / Hinglish)"]
    C -->|Unclear / API Error| FB1["Bilingual Retry Prompt (Skip Gemini & TTS)"]
    D --> E["CareerGuidanceService (Session Memory + FAQ + Placement DB + Gemini)"]
    E --> F["Sarvam TTS (bulbul:v3, POST /text-to-speech)"]
    F -->|Base64 WAV| G["Cached WAV + /api/v1/voice/audio/{audio_id}"]
    F -->|TTS Failure| FB2["Text-Only Fallback Response"]
```

---

## Language Resolution Strategy

1. **Hint Override (`language_hint`):** `English`, `Hindi`, or `Hinglish` (when explicitly provided; `auto` or omitted triggers detection).
2. **Script & Code-Mix Analysis:**
   - Devanagari characters (`\u0900-\u097F`) alone resolve to **Hindi** (`hi-IN`).
   - Mixed Devanagari + English technical terms, or Romanized Hindi markers (`kya`, `hai`, `mujhe`, `batao`, `chahiye`, etc.) alongside English words, resolve to **Hinglish** (`hi-IN` TTS).
   - Otherwise falls back to Sarvam's returned `language_code` (`hi-IN` vs `en-IN`), defaulting to **English** (`en-IN`).

---

## Voice API Reference (Phase 3)

| Method & Path | Purpose | Key Inputs | Key Outputs |
| --- | --- | --- | --- |
| `GET /api/v1/voice/health` | Check Sarvam config & audio cache | None | `sarvam_configured`, `stt_model`, `tts_model`, `speakers`, `audio_cache_ready` |
| `POST /api/v1/voice/stt` | Transcribe uploaded audio | Multipart `file`, optional `language_hint`, `mode` | `transcript`, `detected_language`, `tts_language_code`, `latency_ms` |
| `POST /api/v1/voice/tts` | Synthesize speech from text | JSON `text`, `language`, optional `speaker`, `pace` | `audio_id`, `audio_url`, `latency_ms`, `fallback_text` on error |
| `POST /api/v1/voice/converse` | Full STT → AI/DB → TTS pipeline | Multipart `file`, optional `student_id`, `session_id`, `language_hint`, query `include_audio` | `transcript`, `detected_language`, `response_text`, `audio_url`, `eligible_placements`, `retrieved_faqs`, `timings_ms` |
| `GET /api/v1/voice/audio/{audio_id}` | Stream/download synthesized WAV | Path `audio_id` (hex UUID) | `audio/wav` binary stream |

---

## Performance, Cost & Resilience Guards

- **Local Pre-Validation:** Empty files, non-audio extensions/MIME types, and files >15 MB fail fast with `400 Bad Request` before any Sarvam API call.
- **Avoided Downstream Calls:** If STT returns empty/unclear speech or fails upstream, Gemini and TTS are skipped (`ai_ms = 0`, `tts_ms = 0`).
- **Per-Stage Timings:** Every `/voice/converse` response returns `timings_ms` (`stt_ms`, `ai_ms`, `tts_ms`, `total_ms`) for latency monitoring.
- **Graceful Degradation:** If Sarvam TTS times out, hits rate limits (`429`), or lacks an API key, `/voice/converse` still succeeds with the grounded `response_text` and `tts_status="fallback_text_only:<reason>"`.
- **Key Security:** `SARVAM_API_KEY` is stored only in `.env`, sent only via backend `api-subscription-key` headers, and scrubbed from logged/returned error messages.
