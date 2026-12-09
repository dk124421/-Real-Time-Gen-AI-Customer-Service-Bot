"""Centralized application configuration using Pydantic Settings."""

from datetime import datetime, time
from functools import lru_cache
from pathlib import Path
from typing import List, Union
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration schema with environment loading."""

    # --- Application Meta ---
    app_name: str = "Real Time Gen AI Customer Service Bot"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"
    secret_key: str = "dev-insecure-secret-key-change-in-production"
    require_api_auth: bool = True
    agent_api_key: str = "dev-agent-key-change-me"
    admin_api_key: str = "dev-admin-key-change-me"

    # --- Directories & Database ---
    base_dir: Path = Path(__file__).resolve().parent.parent.parent
    database_url: str = "sqlite:///./data/app.db"
    documents_dir: Path = Field(default=Path("./data/documents"))
    quarantine_dir: Path = Field(default=Path("./data/quarantine"))
    uploads_dir: Path = Field(default=Path("./data/uploads"))
    vector_store_dir: Path = Field(default=Path("./data/vector_store"))

    # --- AI & LLM Providers ---
    google_api_key: str = ""
    openai_api_key: str = ""
    default_embedding_model: str = "all-MiniLM-L6-v2"
    default_llm_model: str = "gemini-1.5-flash"

    # --- Knowledge Base Pipeline (Task 1) ---
    kb_update_cron: str = "0 2 * * *"
    maintenance_window_start: str = "02:00"
    maintenance_window_end: str = "04:00"
    retry_intervals_minutes: Union[List[int], str] = [15, 30, 60]
    quality_gate_min_accuracy: float = 0.85
    quality_gate_min_grounding: float = 0.80
    health_check_window_minutes: int = 5

    # --- Multimodal & OCR Processing (Task 2) ---
    max_file_size_mb: int = 20
    async_processing_threshold_seconds: int = 30
    file_retention_hours: int = 24
    allowed_file_extensions: Union[List[str], str] = ["pdf", "png", "jpg", "jpeg"]

    # --- Ticketing & SLA Engine (Task 3) ---
    business_hours_start: str = "09:00"
    business_hours_end: str = "18:00"
    business_days: Union[List[int], str] = [0, 1, 2, 3, 4]  # Monday=0, Friday=4
    configured_holidays: Union[List[str], str] = []  # List of "YYYY-MM-DD" holiday strings
    sla_warning_threshold: float = 0.75
    sla_p1_hours: float = 2.0
    sla_p2_hours: float = 6.0
    sla_p3_hours: float = 24.0
    sla_p4_hours: float = 48.0

    # --- Sentiment & Escalations (Task 5) ---
    negative_conversation_timeout_minutes: int = 15
    max_consecutive_negative_messages: int = 2

    # --- Multilingual & Sessions (Task 6) ---
    supported_languages: Union[List[str], str] = ["en", "es", "fr", "hi"]
    default_language: str = "en"
    confidence_threshold: float = 0.65
    session_inactivity_timeout_minutes: int = 30
    session_restore_window_hours: int = 24
    min_context_messages: int = 10

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("retry_intervals_minutes", mode="before")
    @classmethod
    def parse_retry_intervals(cls, v):
        if isinstance(v, str):
            return [int(x.strip()) for x in v.split(",") if x.strip()]
        return v

    @field_validator("allowed_file_extensions", mode="before")
    @classmethod
    def parse_file_extensions(cls, v):
        if isinstance(v, str):
            return [x.strip().lower() for x in v.split(",") if x.strip()]
        return v

    @field_validator("business_days", mode="before")
    @classmethod
    def parse_business_days(cls, v):
        if isinstance(v, str):
            return [int(x.strip()) for x in v.split(",") if x.strip()]
        return v

    @field_validator("configured_holidays", mode="before")
    @classmethod
    def parse_holidays(cls, v):
        if isinstance(v, str):
            return [x.strip() for x in v.split(",") if x.strip()]
        return v

    @field_validator("supported_languages", mode="before")
    @classmethod
    def parse_languages(cls, v):
        if isinstance(v, str):
            return [x.strip().lower() for x in v.split(",") if x.strip()]
        return v

    def resolve_paths(self):
        """Ensure runtime directories are created and paths resolved."""
        for path_attr in [
            "documents_dir",
            "quarantine_dir",
            "uploads_dir",
            "vector_store_dir",
        ]:
            path = getattr(self, path_attr)
            if not path.is_absolute():
                path = self.base_dir / path
            path.mkdir(parents=True, exist_ok=True)
            setattr(self, path_attr, path)

    def is_within_maintenance_window(self, check_time: time = None) -> bool:
        """Evaluate if the provided or current time falls within the maintenance window."""
        if check_time is None:
            check_time = datetime.now().time()
        start_parts = [int(p) for p in self.maintenance_window_start.split(":")]
        end_parts = [int(p) for p in self.maintenance_window_end.split(":")]
        start_t = time(start_parts[0], start_parts[1])
        end_t = time(end_parts[0], end_parts[1])

        if start_t <= end_t:
            return start_t <= check_time <= end_t
        else:  # Spans midnight
            return check_time >= start_t or check_time <= end_t

    def is_within_business_hours(self, check_dt: datetime = None) -> bool:
        """Evaluate if the datetime is on a business day within business hours."""
        if check_dt is None:
            check_dt = datetime.now()

        if check_dt.weekday() not in self.business_days:
            return False

        start_parts = [int(p) for p in self.business_hours_start.split(":")]
        end_parts = [int(p) for p in self.business_hours_end.split(":")]
        start_t = time(start_parts[0], start_parts[1])
        end_t = time(end_parts[0], end_parts[1])

        return start_t <= check_dt.time() <= end_t


@lru_cache()
def get_settings() -> Settings:
    """Singleton getter for application settings."""
    settings = Settings()
    settings.resolve_paths()
    return settings
