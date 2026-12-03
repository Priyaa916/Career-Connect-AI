"""Resilience utilities: bilingual fallback messages, retry classification, and async rate limiter."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Deque, Dict

FALLBACK_MESSAGES: Dict[str, Dict[str, str]] = {
    "gemini_unavailable": {
        "English": "Our AI mentor is experiencing high demand right now. Based on your saved profile, I can still share verified placement deadlines or log a coordinator callback for you.",
        "Hindi": "Hamare AI mentor par abhi adhik load hai. Main aapko database se verified placement dates bata sakti hoon ya aapke liye callback schedule kar sakti hoon.",
    },
    "sarvam_unavailable": {
        "English": "Voice processing is temporarily unavailable. Let us continue with standard voice prompts or you can request a callback by pressing 9.",
        "Hindi": "Voice processing mein abhi thodi samasya hai. Kripya apna sawal dobara bolein ya callback ke liye 9 dabayein.",
    },
    "twilio_unavailable": {
        "English": "Telephony gateway could not complete the connection right now. The attempt has been logged for automatic retry.",
        "Hindi": "Abhi call connect nahi ho saki. System isse retry queue mein daal raha hai.",
    },
    "database_error": {
        "English": "We are experiencing a temporary database issue. Please press 9 to request a placement coordinator callback.",
        "Hindi": "Database mein abhi temporary samasya hai. Kripya callback ke liye 9 dabayein.",
    },
    "unclear_speech": {
        "English": "I could not hear that clearly. Please repeat your question briefly, or press 9 for a callback.",
        "Hindi": "Maaf kijiye, aapki aawaz saaf sunai nahi di. Kripya dobara bolein, ya callback ke liye 9 dabayein.",
    },
    "silence": {
        "English": "Are you still there? Please ask your question, or press 9 to schedule a callback.",
        "Hindi": "Kya aap line par hain? Kripya apna sawal poochein, ya callback ke liye 9 dabayein.",
    },
}

_NON_RETRYABLE_CODES = {
    "missing_credentials",
    "consent_revoked",
    "student_not_found",
    "invalid_number",
    "twilio_21211",  # Twilio invalid 'To' phone number
    "twilio_21614",  # Twilio non-mobile / unverified number
}


def get_fallback_message(key: str, language: str = "English") -> str:
    lang_bucket = "Hindi" if language.lower() in {"hindi", "hinglish"} else "English"
    entry = FALLBACK_MESSAGES.get(key) or FALLBACK_MESSAGES["gemini_unavailable"]
    return entry[lang_bucket]


def is_retryable_call_error(error_code: str | None) -> bool:
    if not error_code:
        return True
    return error_code.lower() not in _NON_RETRYABLE_CODES


class AsyncRateLimiter:
    """Sliding-window async rate limiter (max N dispatches per 60 seconds)."""

    def __init__(self, max_per_minute: int) -> None:
        self._max_per_minute = max(1, int(max_per_minute))
        self._timestamps: Deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                while self._timestamps and (now - self._timestamps[0]) >= 60.0:
                    self._timestamps.popleft()

                if len(self._timestamps) < self._max_per_minute:
                    self._timestamps.append(now)
                    return

                wait_for = 60.0 - (now - self._timestamps[0])
            await asyncio.sleep(min(max(wait_for, 0.05), 1.0))
