"""Core configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB_PATH = PROJECT_ROOT / "careerconnect.db"
DATA_DIR = PROJECT_ROOT / "data"


class Settings(BaseSettings):
    """Application settings sourced from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CareerConnect AI"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    public_base_url: str = "http://localhost:8000"

    database_url: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # External providers (used in Phases 2-5)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 15.0
    gemini_max_retries: int = 2

    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_speaker_en: str = "kavya"
    sarvam_tts_speaker_hi: str = "shubh"
    sarvam_timeout_seconds: float = 20.0
    sarvam_max_retries: int = 2
    audio_cache_dir: str = str((PROJECT_ROOT / "backend" / "audio_cache").as_posix())

    # Authentic American English TTS (edge_tts | openai | elevenlabs | sarvam)
    english_tts_provider: str = "edge_tts"
    english_tts_voice: str = "en-US-JennyNeural"
    english_tts_rate: str = "-8%"
    english_tts_pitch: str = "-4Hz"
    openai_api_key: str = ""
    openai_tts_voice: str = "nova"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"

    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    twilio_validate_webhooks: bool = False
    twilio_english_voice: str = "Polly.Joanna-Neural"
    twilio_english_lang: str = "en-US"
    use_sarvam_tts_for_english_calls: bool = False

    outbound_max_concurrency: int = 5
    outbound_rate_limit_per_minute: int = 30
    outbound_max_retries: int = 3
    outbound_retry_backoff_seconds: float = 2.0
    outbound_max_retry_delay_seconds: float = 60.0

    # Optional Redis / Celery for distributed production workers
    redis_url: str = ""
    celery_broker_url: str = ""

    # Optional Admin API protection (leave empty in local dev; set in production)
    admin_api_key: str = ""

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
