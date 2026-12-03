# Locust Load-Testing Report

## Test Configuration & Scope
- **Tool:** Locust `2.48.0` ([inbound_load_test.py](file:///C:/Users/HP/.gemini/antigravity/scratch/CareerConnect-AI/load_testing/inbound_load_test.py))
- **Command:** `locust -f load_testing/inbound_load_test.py --headless -u 25 -r 5 -t 15s --host http://127.0.0.1:8016`
- **Environment:** Single local FastAPI + Uvicorn process + temporary SQLite DB (fallback AI mode without external Gemini/Sarvam/Twilio network calls; no real PSTN calls placed).
- **Simulated Traffic:** 25 concurrent users (`InboundStudentSessionUser` + `AdminDashboardUser`), ramp-up `5 users/sec`, `15 seconds`.

---

## Observed Results

| Method & Endpoint | Requests | Failures | Median (ms) | Avg (ms) | Min (ms) | Max (ms) | p95 (ms) | Req/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /api/v1/health` | 7 | 0 | 96 | 71.76 | 16.90 | 119.28 | 119 | 2.19 |
| `GET /api/v1/students/{id}/eligible-placements` | 7 | 0 | 110 | 118.29 | 17.39 | 316.58 | 316 | 2.19 |
| `GET /api/v1/placements/{drive}` | 3 | 0 | 78 | 72.41 | 28.37 | 110.70 | 110 | 0.94 |
| `POST /api/v1/faqs/query` | 3 | 0 | 19 | 19.95 | 15.60 | 24.90 | 24 | 0.94 |
| `POST /api/v1/career-guidance/ask` | 7 | 0 | 20 | 94.57 | 14.09 | 448.80 | 448 | 2.19 |
| `POST /api/v1/twilio/inbound` | 3 | 0 | 140 | 138.72 | 121.67 | 150.91 | 150 | 0.94 |
| `POST /api/v1/twilio/status` | 2 | 0 | 140 | 102.90 | 63.98 | 141.81 | 140 | 0.63 |
| `GET /api/v1/calls/summary` | 8 | 0 | 120 | 131.24 | 17.11 | 487.05 | 487 | 2.51 |
| `GET /api/v1/calls` | 7 | 0 | 47 | 111.35 | 18.10 | 487.53 | 487 | 2.19 |
| `GET /api/v1/campaigns/worker-health` | 4 | 0 | 130 | 164.84 | 16.62 | 461.88 | 460 | 1.25 |
| **Aggregated** | **51** | **0 (0.0%)** | **64** | **105.49** | **14.09** | **487.53** | **460** | **15.99** |

---

## Bottleneck Analysis & Production Recommendations
1. **Database Write Contention:** Under local SQLite, write-heavy webhook endpoints (`POST /twilio/inbound`, `POST /twilio/status`) show higher median latency (`140 ms`) than read/FAQ routes (`19 ms`). Production scale requires PostgreSQL + `PgBouncer`.
2. **External AI/Speech Latency:** In live calls, external network calls to Gemini (300–1,200 ms) and Sarvam STT/TTS (250–800 ms) dominate total turn time; keep async HTTP pooling, bounded timeouts, and Redis-backed session memory (`docs/scaling.md`) for high concurrency.
