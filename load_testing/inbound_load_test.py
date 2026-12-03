"""Locust load-testing script simulating concurrent inbound API & voice-call sessions.

Simulates concurrent student/admin sessions against CareerConnect AI without placing real PSTN calls.
Usage:
    locust -f load_testing/inbound_load_test.py --headless -u 25 -r 5 -t 20s --host http://127.0.0.1:8000
"""

from __future__ import annotations

import random
import uuid

from locust import HttpUser, between, task

SAMPLE_STUDENT_IDS = [f"CC2027{str(i).zfill(3)}" for i in range(1, 31)]
SAMPLE_DRIVE_CODES = [f"DRV-2027-{str(i).zfill(3)}" for i in range(1, 13)]


class InboundStudentSessionUser(HttpUser):
    """Simulates concurrent inbound student sessions (Twilio webhooks + guidance + FAQs + interviews)."""

    wait_time = between(0.2, 0.8)

    @task(3)
    def health_check(self):
        self.client.get("/api/v1/health", name="GET /api/v1/health")

    @task(3)
    def lookup_student_eligibility(self):
        sid = random.choice(SAMPLE_STUDENT_IDS)
        self.client.get(
            f"/api/v1/students/{sid}/eligible-placements",
            name="GET /api/v1/students/{id}/eligible-placements",
        )

    @task(2)
    def query_placements(self):
        drive = random.choice(SAMPLE_DRIVE_CODES)
        self.client.get(f"/api/v1/placements/{drive}", name="GET /api/v1/placements/{drive}")

    @task(3)
    def query_faq(self):
        queries = [
            "What are the eligibility criteria and minimum CGPA?",
            "When are the upcoming coding assessment dates?",
            "How should I prepare my placement resume?",
        ]
        self.client.post(
            "/api/v1/faqs/query",
            json={"query": random.choice(queries), "language": "English"},
            name="POST /api/v1/faqs/query",
        )

    @task(2)
    def career_guidance_session(self):
        sid = random.choice(SAMPLE_STUDENT_IDS)
        self.client.post(
            "/api/v1/career-guidance/ask",
            json={
                "student_id": sid,
                "question": "Which upcoming drives match my profile and what skills should I revise?",
                "session_id": f"locust-{uuid.uuid4().hex[:10]}",
            },
            name="POST /api/v1/career-guidance/ask",
        )

    @task(2)
    def simulated_inbound_twilio_webhook(self):
        call_sid = f"CA_LOCUST_{uuid.uuid4().hex[:12]}"
        phone = f"+919000000{random.randint(101, 130)}"
        with self.client.post(
            "/api/v1/twilio/inbound",
            data={"CallSid": call_sid, "From": phone, "To": "+15550009999"},
            name="POST /api/v1/twilio/inbound",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200 and "<Gather" in resp.text:
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

        # Finalize simulated call via status callback so memory is cleaned up
        self.client.post(
            "/api/v1/twilio/status",
            data={"CallSid": call_sid, "CallStatus": "completed", "CallDuration": "15"},
            name="POST /api/v1/twilio/status",
        )


class AdminDashboardUser(HttpUser):
    """Simulates concurrent admin dashboard polling (call logs, summary, campaigns)."""

    wait_time = between(0.5, 1.5)

    @task(2)
    def call_summary(self):
        self.client.get("/api/v1/calls/summary", name="GET /api/v1/calls/summary")

    @task(2)
    def list_calls(self):
        self.client.get("/api/v1/calls?limit=25", name="GET /api/v1/calls")

    @task(1)
    def worker_health(self):
        self.client.get("/api/v1/campaigns/worker-health", name="GET /api/v1/campaigns/worker-health")
