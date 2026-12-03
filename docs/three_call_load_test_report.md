# CareerConnect AI — 3 Simultaneous Call Workflows Load Test Report

- **Generated At:** 2026-12-03 19:22:55 UTC
- **Execution Mode:** Automated Python `asyncio` + `httpx.AsyncClient` against live local FastAPI + Uvicorn + isolated SQLite DB
- **Simulation Scope:** Twilio REST, Sarvam STT/TTS, and Gemini external network calls are mocked in-process so measurements capture FastAPI routing, SQLAlchemy/SQLite persistence, conversation state, intent/FAQ retrieval, and TwiML generation with **zero real PSTN calls**.
- **Concurrency & Waves:** **3 simultaneous call workflows per wave** x **5 waves** (**15 total full call workflows**, **60 HTTP requests**)

## Aggregate Results

| Metric | Measured Value |
| --- | --- |
| Peak Simultaneous Call Workflows | 3 |
| Total Call Workflows Executed | 15 |
| Workflow Success Rate | 100.00% (15/15) |
| Failed Workflows | 0 |
| Total HTTP Requests | 60 (60 succeeded, 0 failed) |
| Total Elapsed Time | 3.443 s |
| Workflow Throughput | 4.36 workflows/s |
| HTTP Request Throughput | 17.43 req/s |
| HTTP Latency (Min / Avg / P50 / P95 / Max) | 20.38 / 164.13 / 143.29 / 303.30 / 532.90 ms |

## Per-Workflow End-to-End Summary

| Workflow | Runs | Successes | Failures | Avg Total (ms) | P50 (ms) | P95 (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Workflow A: Inbound English (Verified) | 5 | 5 | 0 | 627.84 | 581.61 | 1039.71 | 1039.71 |
| Workflow B: Inbound Hindi/Hinglish | 5 | 5 | 0 | 657.16 | 587.42 | 1054.53 | 1054.53 |
| Workflow C: Outbound Drive Notification | 5 | 5 | 0 | 685.54 | 613.44 | 1092.68 | 1092.68 |

## Per-Endpoint HTTP Latency Breakdown

| Endpoint Step | Requests | Failures | Min (ms) | Avg (ms) | P50 (ms) | P95 (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `POST /twilio/inbound` | 10 | 0 | 51.01 | 202.74 | 131.64 | 528.00 | 528.00 |
| `POST /twilio/turn` | 15 | 0 | 102.99 | 176.85 | 163.92 | 291.66 | 291.66 |
| `POST /twilio/status` | 15 | 0 | 41.19 | 128.84 | 146.93 | 243.37 | 243.37 |
| `GET /calls/{call_id}` | 5 | 0 | 21.24 | 107.91 | 125.23 | 184.62 | 184.62 |
| `GET /calls/{call_id}/transcript` | 5 | 0 | 20.38 | 93.74 | 97.58 | 143.29 | 143.29 |
| `POST /twilio/outbound/call` | 5 | 0 | 109.99 | 260.44 | 214.13 | 532.90 | 532.90 |
| `POST /twilio/outbound/twiml` | 5 | 0 | 77.07 | 184.89 | 173.26 | 264.41 | 264.41 |

## Note on Live Cloud & PSTN Measurements

- Live network round-trip latency against external **Sarvam AI (STT/TTS)**, **Google Gemini API**, and **Twilio PSTN carrier trunks** under 3+ concurrent real phone calls is **Pending** active cloud/PSTN verification and is therefore omitted rather than estimated.
