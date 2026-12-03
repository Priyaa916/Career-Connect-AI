# Failure Handling & Fallback Guide

CareerConnect AI is designed so external provider failures, poor audio, or network interruptions **never** crash the backend or leave a caller waiting in silence.

## Failure Matrix

| Failure Scenario | Detection | Automated Recovery / Fallback | Persistence & Logging |
| --- | --- | --- | --- |
| **Twilio API Outage / REST Error** | `TwilioRestException` or network exception in `TwilioService` | Returns structured `TwilioCallResult(ok=False)`; worker schedules exponential-backoff retry if transient | Logged in `call_logs.error_details` and `campaign_recipients.retry_history` (secrets redacted) |
| **Gemini Timeout / 429 Rate Limit / Missing Key** | `asyncio.TimeoutError`, `429` / `RESOURCE_EXHAUSTED`, empty key | Retries transient calls (`GEMINI_MAX_RETRIES`), then falls back to deterministic DB-grounded guidance or rubric scoring + callback option | `ai_provider_status="fallback:<reason>"`; `call_logs.error_details` updated if unexpected turn exception occurs |
| **Sarvam STT Failure** | HTTP 4xx/5xx, `429`, timeout, empty/corrupt upload | Local pre-validation avoids wasted API calls; `/voice/converse` returns bilingual retry prompt without calling Gemini/TTS | `stt_status="error:<code>"`, `stt_ms` recorded |
| **Sarvam TTS Failure** | HTTP 4xx/5xx, `429`, timeout, missing key | `/voice/converse` returns full `response_text` (`tts_status="fallback_text_only:<code>"`); Twilio calls automatically fall back to `<Say>` voice | `tts_latency_ms` recorded; caller hears `<Say>` instead of dead air |
| **Database Connection / Turn Error** | `SQLAlchemyError` or unexpected exception in `CallSessionService.handle_caller_turn` | Caught safely; plays predefined bilingual fallback (`FALLBACK_MESSAGES["gemini_unavailable"]`) with callback option (`Press 9`) | Preserves prior transcript and records error string |
| **Network Interruptions** | `httpx.RequestError` / `TimeoutException` | Bounded timeouts + exponential backoff retries in Gemini, Sarvam, and worker pool | Worker catches per-recipient exceptions without stopping the rest of the campaign |
| **No Answer / Busy** | Twilio `/status` callback (`no-answer`, `busy`, `failed`) | If `retry_count < max_retries` and campaign is `running`, schedules `retry_scheduled` with exponential backoff | Updates `call_logs.status`, `outcome`, `ended_at`, and `campaign_recipients.retry_history` |
| **Invalid Phone Number** | Twilio error codes (`21211`, `21614`) or `consent_revoked` | Classified as non-retryable by `is_retryable_call_error()`; fails immediately without wasting retries | Marked terminal in `retry_history` |
| **Call Disconnection** | Twilio terminal `/status` (`completed`, `canceled`, `failed`) or WS disconnect | Sets `ended_at`, finalizes `outcome`, clears `ConversationMemoryManager` session | Transcript up to disconnection is preserved in `call_logs.transcript` |
| **Silence & Unclear Speech** | Empty `SpeechResult` / `RecordingUrl` or blank STT transcript | 1st silence prompts politely in caller's language; 2nd silence logs `callback_requested=True` and closes politely | `silence_count` and `callback_requested` persisted in `call_logs` |

## Central Fallback Catalog
Predefined bilingual prompts are centralized in [resilience.py](file:///C:/Users/HP/.gemini/antigravity/scratch/CareerConnect-AI/backend/app/core/resilience.py) (`get_fallback_message(key, language)`).
