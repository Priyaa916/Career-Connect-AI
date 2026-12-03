# Outbound Campaign Workflow & Concurrent Worker Architecture

## 1. Campaign Lifecycle

```mermaid
stateDiagram-v2
    [*] --> draft: Create / Upload CSV
    draft --> running: POST /start
    running --> paused: POST /pause
    paused --> running: POST /resume
    running --> completed: All recipients processed
    draft --> cancelled: POST /cancel
    running --> cancelled: POST /cancel
    paused --> cancelled: POST /cancel
```

1. **Preview (`POST /api/v1/campaigns/preview-eligible`):** Evaluates branch, CGPA, backlog rules, and `call_consent`, returning both selected and excluded lists with reasons.
2. **Create (`POST /api/v1/campaigns` or `/upload-csv`):** Deduplicates student IDs, respects optional `idempotency_key`, and stores `CampaignRecipient` rows protected by `UNIQUE (campaign_id, student_id)`.
3. **Start / Pause / Resume / Cancel:** Admins control dispatch without blocking FastAPI request handlers. Cancelling transitions all `pending` and `retry_scheduled` recipients to `cancelled`.

---

## 2. Local Worker Pool Architecture (8 GB RAM Laptop Friendly)

For local development, CareerConnect AI runs an in-process **async worker pool** (`CampaignManager` in [campaign_worker.py](file:///C:/Users/HP/.gemini/antigravity/scratch/CareerConnect-AI/backend/app/workers/campaign_worker.py)):
- **Concurrency Cap:** `asyncio.Semaphore(max_concurrency)` (default `OUTBOUND_MAX_CONCURRENCY=5`, supporting 5+ simultaneous outbound calls without ever exceeding the cap).
- **Rate Limiter:** `AsyncRateLimiter` enforces a sliding-window `OUTBOUND_RATE_LIMIT_PER_MINUTE` ceiling.
- **Atomic Claim:** Before dialing, a worker executes an atomic SQL `UPDATE` (`WHERE id = :id AND status IN ('pending', 'retry_scheduled')`) so two concurrent workers can never dial the same queued recipient twice.
- **Exponential Backoff Retries:** Transient errors (`busy`, `no-answer`, `failed`, `timeout`, `rate_limited`, `twilio_error`) schedule `next_retry_at = now + min(max_delay, base * 2^(retry_count - 1))` and append structured entries to `retry_history`. Permanent errors (`missing_credentials`, `consent_revoked`, invalid phone codes) fail immediately.

---

## 3. Production Scaling Path (Redis + Distributed Workers)

To scale beyond a single FastAPI process (e.g., 10,000-student outbound campaigns across multiple worker nodes):
1. **PostgreSQL:** Replace SQLite with managed PostgreSQL for row-level `SELECT ... FOR UPDATE SKIP LOCKED` and multi-writer throughput.
2. **Redis Broker + Distributed Workers (Celery / ARQ / Dramatiq):** Replace `CampaignManager._tasks` with a Redis-backed job queue so `POST /campaigns/{id}/start` enqueues recipient jobs onto a distributed worker fleet.
3. **Global Distributed Rate Limiter:** Store token-bucket counters in Redis (`INCR` + `EXPIRE` / Lua script) so all worker pods share Twilio CPS limits cleanly.
4. **Dead-Letter Queue (DLQ):** Route exhausted retries (`retry_count >= max_retries`) into a DLQ for administrator review.
