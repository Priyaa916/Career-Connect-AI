# Scalability Architecture (10,000 Outbound Students & 1,000 Concurrent Inbound Callers)

> **Important Scope Disclaimer:** The local development setup (single FastAPI process + SQLite + in-memory `ConversationMemoryManager` on an 8 GB RAM laptop) is designed for development, demos, and moderate concurrency (5+ outbound workers). It is **not** claimed to independently handle 1,000 simultaneous PSTN calls on a single SQLite process.

---

## 1. Scaling Outbound Campaigns to 10,000+ Student Records

1. **Deduplicated Queue Persistence:** `campaign_recipients` enforces `UNIQUE (campaign_id, student_id)` at the database level and uses atomic `UPDATE` claims so multiple workers never double-dial a student.
2. **Distributed Task Queue (Redis + Celery):** Replace the single-process `asyncio` task loop with [celery_app.py](file:///C:/Users/HP/.gemini/antigravity/scratch/CareerConnect-AI/backend/app/workers/celery_app.py) backed by Redis (`REDIS_URL` / `CELERY_BROKER_URL`).
3. **Chunked Batch Enqueueing & Rate Limiting:** Insert recipients in 500-row batches and enforce Twilio CPS (calls per second) using a centralized Redis sliding-window rate limiter across all worker containers.
4. **Retry & Dead-Letter Queues:** Transient failures (`busy`, `no-answer`, `429`, `5xx`) use capped exponential backoff (`OUTBOUND_RETRY_BACKOFF_SECONDS`, `OUTBOUND_MAX_RETRY_DELAY_SECONDS`), while exhausted failures route to a review queue.

---

## 2. Production Architecture for 1,000 Simultaneous Inbound Callers

```mermaid
flowchart LR
    CALLERS["1,000 Simultaneous Twilio Inbound Calls"] --> LB["Cloud Load Balancer (TLS Termination + Sticky WS)"]
    LB --> API_POOL["Horizontally Scaled FastAPI + Uvicorn/Gunicorn Pods (20-30 instances)"]
    API_POOL --> REDIS["Managed Redis Cluster (Session Memory, Rate Limits, Celery Broker)"]
    API_POOL --> PG["Managed PostgreSQL (Primary + Read Replicas + PgBouncer)"]
    API_POOL --> OBJ["S3 / R2 Shared Audio Cache (or Streaming Media)"]
    API_POOL --> AI_PROVIDERS["Gemini & Sarvam APIs (Pooled Async HTTP + Circuit Breakers)"]
    REDIS --> CELERY_POOL["Autoscaled Celery Worker Fleet (Outbound Campaigns)"]
```

| Layer | Local Dev (Laptop) | 1,000-Concurrent-Caller Production Target |
| --- | --- | --- |
| **Compute** | 1× Uvicorn process | Kubernetes / Render autoscale group (20–30 stateless FastAPI pods) |
| **WebSockets** | In-process FastAPI WS | Load-balanced sticky WebSocket nodes streaming 8kHz μ-law frames |
| **Session Memory** | In-memory `ConversationMemoryManager` | Redis hash/JSON keys with TTL (`session:{call_id}`) shared across all pods |
| **Database** | SQLite WAL | Managed PostgreSQL with `PgBouncer` connection pooling + read replicas for lookups |
| **Audio Storage** | Local `backend/audio_cache/` | Direct memory streaming over WebSocket or S3/Cloudflare R2 + CDN |
| **Workers** | `asyncio.Semaphore` pool | Distributed Celery / ARQ workers reading from Redis broker |
