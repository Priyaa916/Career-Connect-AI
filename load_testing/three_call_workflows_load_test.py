"""Concurrent 3-Call Workflow Python Load Test for CareerConnect AI.

Simulates 3 simultaneous telephony call workflows running concurrently across
multiple waves over real HTTP against an isolated local FastAPI/Uvicorn server
(backed by a temporary SQLite database and mocked Twilio/Sarvam/Gemini external
clients so no real PSTN calls or paid API quotas are consumed).

Metrics recorded:
- Per-endpoint HTTP response latency (min, avg, p50, p95, max in ms)
- Per-workflow end-to-end duration across all turns and status completion
- Overall success rate, failure count, peak concurrency, and throughput (req/s, workflows/s)
- Optional Markdown report output (`--report docs/three_call_load_test_report.md`)

Usage (from repository root, using backend venv):
    backend/.venv/Scripts/python.exe load_testing/three_call_workflows_load_test.py --waves 5
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import math
import socket
import statistics
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import uvicorn
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.database.seed import seed_database  # noqa: E402
from app.database.session import Base, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.gemini_service import GeminiResult, get_gemini_service  # noqa: E402
from app.services.memory_service import ConversationMemoryManager, get_memory_manager  # noqa: E402
from app.services.twilio_service import TwilioService, get_twilio_service  # noqa: E402
from app.voice.sarvam_stt import SarvamSTTService, get_sarvam_stt_service  # noqa: E402
from app.voice.sarvam_tts import SarvamTTSService, get_sarvam_tts_service  # noqa: E402

SAMPLE_WAV = (
    b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    b"\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"
)


class _LoadTestGeminiMock:
    """Fast local mock representing Gemini response generation without external network latency."""

    @property
    def is_configured(self) -> bool:
        return True

    @property
    def model_name(self) -> str:
        return "gemini-2.5-flash-loadtest-mock"

    async def generate_text(self, *, system_instruction: str, prompt: str, **_kwargs) -> GeminiResult:
        if "Hindi" in system_instruction or "Hinglish" in system_instruction:
            return GeminiResult(
                ok=True,
                model=self.model_name,
                text="Aap ApexNova Systems aur CloudCraft Digital drives ke liye eligible hain.",
            )
        return GeminiResult(
            ok=True,
            model=self.model_name,
            text="You are eligible for ApexNova Systems (11.5 LPA) and VortexAI Labs (15.0 LPA).",
        )

    async def generate_json(self, **_kwargs) -> GeminiResult:
        return GeminiResult(
            ok=True,
            model=self.model_name,
            parsed_json={"question": "Explain SOLID principles with a Java example."},
        )


class _LoadTestTwilioRestMock:
    """Thread-safe simulated Twilio REST client returning unique SIDs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counter = 0
        self.calls = self

    def create(self, **_kwargs):
        with self._lock:
            self._counter += 1
            sid = f"CA_LOAD_{self._counter:06d}"
        return SimpleNamespace(sid=sid, status="queued")


@dataclass
class RequestMetric:
    workflow: str
    step: str
    status_code: int
    ok: bool
    latency_ms: float
    error: str | None = None


@dataclass
class WorkflowResult:
    workflow: str
    wave: int
    ok: bool
    total_ms: float
    steps: list[RequestMetric] = field(default_factory=list)
    error: str | None = None


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[idx]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _build_local_app(temp_dir: Path):
    db_file = temp_dir / "load_test_3calls.db"
    audio_dir = temp_dir / "audio_cache"

    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    from app.models import call_log, campaign, mock_interview, placement, student  # noqa: F401

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_database(db)

    settings = Settings(
        sarvam_api_key="SARVAM_LOADTEST_MOCK",
        sarvam_max_retries=0,
        audio_cache_dir=str(audio_dir.as_posix()),
        twilio_account_sid="AC_LOADTEST_00000000000000000000",
        twilio_auth_token="loadtest_secret",
        twilio_phone_number="+15550009999",
        twilio_validate_webhooks=False,
        use_sarvam_tts_for_english_calls=True,
        public_base_url="http://127.0.0.1",
    )

    twilio_svc = TwilioService(settings=settings, rest_client=_LoadTestTwilioRestMock())
    stt_svc = SarvamSTTService(
        settings=settings,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(200, json={"transcript": "Placement query", "language_code": "en-IN"})
            )
        ),
    )
    tts_svc = SarvamTTSService(
        settings=settings,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200,
                    json={"request_id": "load-tts", "audios": [base64.b64encode(SAMPLE_WAV).decode("ascii")]},
                )
            )
        ),
        audio_dir=audio_dir,
    )
    gemini_svc = _LoadTestGeminiMock()
    memory = ConversationMemoryManager()

    app = create_app(seed_on_startup=False)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_twilio_service] = lambda: twilio_svc
    app.dependency_overrides[get_sarvam_stt_service] = lambda: stt_svc
    app.dependency_overrides[get_sarvam_tts_service] = lambda: tts_svc
    app.dependency_overrides[get_gemini_service] = lambda: gemini_svc
    app.dependency_overrides[get_memory_manager] = lambda: memory
    return app, engine


async def _timed_request(
    client: httpx.AsyncClient,
    workflow: str,
    step: str,
    method: str,
    url: str,
    **kwargs,
) -> tuple[httpx.Response | None, RequestMetric]:
    t0 = time.perf_counter()
    try:
        resp = await client.request(method, url, **kwargs)
        ms = (time.perf_counter() - t0) * 1000.0
        ok = 200 <= resp.status_code < 400
        return resp, RequestMetric(workflow=workflow, step=step, status_code=resp.status_code, ok=ok, latency_ms=ms)
    except Exception as exc:  # pragma: no cover - captured for load report
        ms = (time.perf_counter() - t0) * 1000.0
        return None, RequestMetric(workflow=workflow, step=step, status_code=0, ok=False, latency_ms=ms, error=str(exc))


async def run_workflow_a_inbound_english(client: httpx.AsyncClient, wave: int) -> WorkflowResult:
    """Workflow A: Inbound verified English placement call (inbound -> turn -> status -> call detail)."""
    wf_name = "Workflow A: Inbound English (Verified)"
    t0 = time.perf_counter()
    metrics: list[RequestMetric] = []
    call_sid = f"CA_LT_EN_W{wave:03d}"

    r1, m1 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/inbound",
        "POST",
        "/api/v1/twilio/inbound",
        data={"CallSid": call_sid, "From": "+919000000101", "To": "+15550009999"},
    )
    metrics.append(m1)
    if not (r1 and m1.ok and "<Gather" in r1.text):
        return WorkflowResult(wf_name, wave, False, (time.perf_counter() - t0) * 1000.0, metrics, "Inbound TwiML failed")

    call_id = r1.text.split("/api/v1/twilio/turn/")[1].split('"')[0]

    r2, m2 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/turn",
        "POST",
        f"/api/v1/twilio/turn/{call_id}",
        data={"SpeechResult": "Which upcoming drives am I eligible for?"},
    )
    metrics.append(m2)
    if not (r2 and m2.ok):
        return WorkflowResult(wf_name, wave, False, (time.perf_counter() - t0) * 1000.0, metrics, "Turn failed")

    r3, m3 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/status",
        "POST",
        "/api/v1/twilio/status",
        data={"CallSid": call_sid, "CallStatus": "completed", "CallDuration": "32"},
    )
    metrics.append(m3)

    r4, m4 = await _timed_request(client, wf_name, "GET /calls/{call_id}", "GET", f"/api/v1/calls/{call_id}")
    metrics.append(m4)

    all_ok = all(m.ok for m in metrics) and (r4 is not None and r4.json().get("status") == "completed")
    return WorkflowResult(wf_name, wave, all_ok, (time.perf_counter() - t0) * 1000.0, metrics)


async def run_workflow_b_inbound_hindi(client: httpx.AsyncClient, wave: int) -> WorkflowResult:
    """Workflow B: Inbound Hindi/Hinglish career & drive query (inbound -> Hindi turn -> status -> transcript)."""
    wf_name = "Workflow B: Inbound Hindi/Hinglish"
    t0 = time.perf_counter()
    metrics: list[RequestMetric] = []
    call_sid = f"CA_LT_HI_W{wave:03d}"

    r1, m1 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/inbound",
        "POST",
        "/api/v1/twilio/inbound",
        data={"CallSid": call_sid, "From": "+919000000102", "To": "+15550009999"},
    )
    metrics.append(m1)
    if not (r1 and m1.ok and "<Gather" in r1.text):
        return WorkflowResult(wf_name, wave, False, (time.perf_counter() - t0) * 1000.0, metrics, "Inbound TwiML failed")

    call_id = r1.text.split("/api/v1/twilio/turn/")[1].split('"')[0]

    r2, m2 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/turn",
        "POST",
        f"/api/v1/twilio/turn/{call_id}",
        data={"SpeechResult": "Hindi mein bataye kya main upcoming drives ke liye eligible hoon?"},
    )
    metrics.append(m2)

    r3, m3 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/status",
        "POST",
        "/api/v1/twilio/status",
        data={"CallSid": call_sid, "CallStatus": "completed", "CallDuration": "38"},
    )
    metrics.append(m3)

    r4, m4 = await _timed_request(
        client,
        wf_name,
        "GET /calls/{call_id}/transcript",
        "GET",
        f"/api/v1/calls/{call_id}/transcript",
    )
    metrics.append(m4)

    all_ok = all(m.ok for m in metrics) and (r4 is not None and len(r4.json().get("transcript", [])) >= 2)
    return WorkflowResult(wf_name, wave, all_ok, (time.perf_counter() - t0) * 1000.0, metrics)


async def run_workflow_c_outbound_drive_alert(client: httpx.AsyncClient, wave: int) -> WorkflowResult:
    """Workflow C: Outbound placement notification call (outbound/call -> twiml -> turn -> status)."""
    wf_name = "Workflow C: Outbound Drive Notification"
    t0 = time.perf_counter()
    metrics: list[RequestMetric] = []

    r1, m1 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/outbound/call",
        "POST",
        "/api/v1/twilio/outbound/call",
        json={"student_id": "CC2027003", "drive_code": "DRV-2027-001", "purpose": "placement_notification"},
    )
    metrics.append(m1)
    if not (r1 and m1.ok and r1.json().get("ok")):
        return WorkflowResult(wf_name, wave, False, (time.perf_counter() - t0) * 1000.0, metrics, "Outbound call failed")

    call_id = r1.json()["call_id"]
    call_sid = r1.json()["twilio_call_sid"]

    r2, m2 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/outbound/twiml",
        "POST",
        f"/api/v1/twilio/outbound/twiml/{call_id}",
        data={"CallSid": call_sid},
    )
    metrics.append(m2)

    r3, m3 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/turn",
        "POST",
        f"/api/v1/twilio/turn/{call_id}",
        data={"SpeechResult": "What are the eligibility requirements and role details?"},
    )
    metrics.append(m3)

    r4, m4 = await _timed_request(
        client,
        wf_name,
        "POST /twilio/status",
        "POST",
        "/api/v1/twilio/status",
        data={"CallSid": call_sid, "CallStatus": "completed", "CallDuration": "41"},
    )
    metrics.append(m4)

    all_ok = all(m.ok for m in metrics)
    return WorkflowResult(wf_name, wave, all_ok, (time.perf_counter() - t0) * 1000.0, metrics)


async def execute_load_test(base_url: str, waves: int) -> tuple[list[WorkflowResult], float]:
    async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as client:
        # Warmup health probe so server startup/pool jitter does not skew metrics
        await client.get("/api/v1/health")
        suite_start = time.perf_counter()
        results: list[WorkflowResult] = []
        for wave in range(1, waves + 1):
            wave_results = await asyncio.gather(
                run_workflow_a_inbound_english(client, wave),
                run_workflow_b_inbound_hindi(client, wave),
                run_workflow_c_outbound_drive_alert(client, wave),
            )
            results.extend(wave_results)
        total_elapsed_s = time.perf_counter() - suite_start
        return results, total_elapsed_s


def format_markdown_report(results: list[WorkflowResult], total_elapsed_s: float, waves: int) -> str:
    all_steps = [step for wf in results for step in wf.steps]
    total_wfs = len(results)
    ok_wfs = sum(1 for wf in results if wf.ok)
    fail_wfs = total_wfs - ok_wfs

    total_reqs = len(all_steps)
    ok_reqs = sum(1 for s in all_steps if s.ok)
    fail_reqs = total_reqs - ok_reqs

    req_latencies = [s.latency_ms for s in all_steps]
    req_rps = total_reqs / total_elapsed_s if total_elapsed_s > 0 else 0.0
    wf_tps = total_wfs / total_elapsed_s if total_elapsed_s > 0 else 0.0

    by_wf: dict[str, list[WorkflowResult]] = {}
    for wf in results:
        by_wf.setdefault(wf.workflow, []).append(wf)

    by_step: dict[str, list[RequestMetric]] = {}
    for s in all_steps:
        by_step.setdefault(s.step, []).append(s)

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines = [
        "# CareerConnect AI — 3 Simultaneous Call Workflows Load Test Report",
        "",
        f"- **Generated At:** {now_iso}",
        "- **Execution Mode:** Automated Python `asyncio` + `httpx.AsyncClient` against live local FastAPI + Uvicorn + isolated SQLite DB",
        "- **Simulation Scope:** Twilio REST, Sarvam STT/TTS, and Gemini external network calls are mocked in-process so measurements capture FastAPI routing, SQLAlchemy/SQLite persistence, conversation state, intent/FAQ retrieval, and TwiML generation with **zero real PSTN calls**.",
        f"- **Concurrency & Waves:** **3 simultaneous call workflows per wave** x **{waves} waves** (**{total_wfs} total full call workflows**, **{total_reqs} HTTP requests**)",
        "",
        "## Aggregate Results",
        "",
        "| Metric | Measured Value |",
        "| --- | --- |",
        f"| Peak Simultaneous Call Workflows | 3 |",
        f"| Total Call Workflows Executed | {total_wfs} |",
        f"| Workflow Success Rate | {(ok_wfs / total_wfs * 100.0) if total_wfs else 0.0:.2f}% ({ok_wfs}/{total_wfs}) |",
        f"| Failed Workflows | {fail_wfs} |",
        f"| Total HTTP Requests | {total_reqs} ({ok_reqs} succeeded, {fail_reqs} failed) |",
        f"| Total Elapsed Time | {total_elapsed_s:.3f} s |",
        f"| Workflow Throughput | {wf_tps:.2f} workflows/s |",
        f"| HTTP Request Throughput | {req_rps:.2f} req/s |",
        f"| HTTP Latency (Min / Avg / P50 / P95 / Max) | {min(req_latencies):.2f} / {statistics.mean(req_latencies):.2f} / {_percentile(req_latencies, 50):.2f} / {_percentile(req_latencies, 95):.2f} / {max(req_latencies):.2f} ms |",
        "",
        "## Per-Workflow End-to-End Summary",
        "",
        "| Workflow | Runs | Successes | Failures | Avg Total (ms) | P50 (ms) | P95 (ms) | Max (ms) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for name, wfs in by_wf.items():
        durs = [w.total_ms for w in wfs]
        ok_cnt = sum(1 for w in wfs if w.ok)
        lines.append(
            f"| {name} | {len(wfs)} | {ok_cnt} | {len(wfs) - ok_cnt} | "
            f"{statistics.mean(durs):.2f} | {_percentile(durs, 50):.2f} | "
            f"{_percentile(durs, 95):.2f} | {max(durs):.2f} |"
        )

    lines.extend(
        [
            "",
            "## Per-Endpoint HTTP Latency Breakdown",
            "",
            "| Endpoint Step | Requests | Failures | Min (ms) | Avg (ms) | P50 (ms) | P95 (ms) | Max (ms) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )

    for step, ms_list in by_step.items():
        vals = [m.latency_ms for m in ms_list]
        fails = sum(1 for m in ms_list if not m.ok)
        lines.append(
            f"| `{step}` | {len(ms_list)} | {fails} | {min(vals):.2f} | "
            f"{statistics.mean(vals):.2f} | {_percentile(vals, 50):.2f} | "
            f"{_percentile(vals, 95):.2f} | {max(vals):.2f} |"
        )

    lines.extend(
        [
            "",
            "## Note on Live Cloud & PSTN Measurements",
            "",
            "- Live network round-trip latency against external **Sarvam AI (STT/TTS)**, **Google Gemini API**, and **Twilio PSTN carrier trunks** under 3+ concurrent real phone calls is **Pending** active cloud/PSTN verification and is therefore omitted rather than estimated.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 3 simultaneous call workflows load test.")
    parser.add_argument("--waves", type=int, default=5, help="Number of 3-call concurrent waves to execute.")
    parser.add_argument("--base-url", type=str, default=None, help="Optional existing server URL (otherwise starts isolated local Uvicorn).")
    parser.add_argument(
        "--report",
        type=str,
        default=str(REPO_ROOT / "docs" / "three_call_load_test_report.md"),
        help="Markdown file path where measured results will be saved.",
    )
    args = parser.parse_args()

    if args.base_url:
        results, elapsed = asyncio.run(execute_load_test(args.base_url, args.waves))
    else:
        with tempfile.TemporaryDirectory(prefix="cc_3call_load_") as tmp_str:
            tmp_path = Path(tmp_str)
            app, engine = _build_local_app(tmp_path)
            port = _find_free_port()
            config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
            server = uvicorn.Server(config)
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()

            try:
                deadline = time.time() + 10.0
                while not server.started and time.time() < deadline:
                    time.sleep(0.05)
                if not server.started:
                    raise RuntimeError("Local Uvicorn server failed to start for load test.")

                results, elapsed = asyncio.run(execute_load_test(f"http://127.0.0.1:{port}", args.waves))
            finally:
                server.should_exit = True
                thread.join(timeout=5.0)
                engine.dispose()

    report_md = format_markdown_report(results, elapsed, args.waves)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_md, encoding="utf-8")

    print(report_md)
    failures = sum(1 for r in results if not r.ok)
    return 1 if failures > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
