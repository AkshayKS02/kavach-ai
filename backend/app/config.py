"""Typed environment configuration loader for the Kavach FastAPI backend."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import os
from pathlib import Path
from typing import Optional

from app.rules.cashflow import DEFAULT_OPPORTUNITY_COST_ANNUAL_RATE

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_ALLOWED_ORIGINS = [
    "http://localhost:8081",
    "http://localhost:19006",
    "http://localhost:3000",
]


def parse_bool_env(raw: Optional[str], default: bool = False) -> bool:
    """Parse common truthy/falsy environment variable strings."""
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off", ""):
        return False
    return default


def _parse_origins(raw: Optional[str]) -> list[str]:
    if raw is None:
        return list(_DEFAULT_ALLOWED_ORIGINS)
    origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return origins


def _parse_rate(raw: Optional[str], default: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        return default
    if not math.isfinite(value) or value < 0 or value > 1:
        return default
    return value


def _parse_positive_int(raw: Optional[str], default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return value if value > 0 else default


@dataclass(frozen=True)
class Settings:
    """Runtime settings read from environment variables (zero secrets exposed)."""

    mock_ai: bool = False
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_ms: int = 60_000
    sarvam_api_key: Optional[str] = None
    sarvam_tts_model: str = "bulbul:v4-flash"
    sarvam_tts_speaker: str = "chaitra_kn_conversation"
    sarvam_tts_per_finding: bool = False
    supabase_url: Optional[str] = None
    supabase_service_role_key: Optional[str] = None
    storage_signed_url_ttl_seconds: int = 1800
    device_token_pepper: Optional[str] = None
    auth_require_device_token: bool = False
    allow_legacy_device_id: bool = True
    local_media_signing_secret: Optional[str] = None
    allowed_origins: list[str] = field(default_factory=lambda: list(_DEFAULT_ALLOWED_ORIGINS))
    deposit_opportunity_cost_rate: float = DEFAULT_OPPORTUNITY_COST_ANNUAL_RATE
    local_db_path: Path = _BACKEND_DIR / ".local" / "kavach.db"
    local_storage_dir: Path = _BACKEND_DIR / ".local" / "storage"
    public_base_url: Optional[str] = None
    max_scan_pages: int = 10

    @property
    def has_supabase_config(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def should_mock_ai(self) -> bool:
        return self.mock_ai or not self.gemini_api_key

    @property
    def should_mock_tts(self) -> bool:
        return self.mock_ai or not self.sarvam_api_key

    @property
    def storage_backend(self) -> str:
        return "supabase" if self.has_supabase_config else "local"


def _clean_env(name: str) -> Optional[str]:
    val = os.getenv(name)
    if val is None:
        return None
    stripped = val.strip()
    return stripped or None


def load_settings() -> Settings:
    """Build a fresh Settings instance from the current process environment."""
    db_path_raw = _clean_env("LOCAL_DB_PATH")
    storage_dir_raw = _clean_env("LOCAL_STORAGE_DIR")
    public_base_raw = _clean_env("PUBLIC_BASE_URL")

    return Settings(
        mock_ai=parse_bool_env(os.getenv("MOCK_AI"), default=False),
        gemini_api_key=_clean_env("GEMINI_API_KEY"),
        gemini_model=_clean_env("GEMINI_MODEL") or "gemini-3.5-flash-lite",
        gemini_timeout_ms=_parse_positive_int(
            os.getenv("GEMINI_TIMEOUT_MS"),
            default=60_000,
        ),
        sarvam_api_key=_clean_env("SARVAM_API_KEY"),
        sarvam_tts_model=_clean_env("SARVAM_TTS_MODEL") or "bulbul:v4-flash",
        sarvam_tts_speaker=_clean_env("SARVAM_TTS_SPEAKER") or "chaitra_kn_conversation",
        sarvam_tts_per_finding=parse_bool_env(os.getenv("SARVAM_TTS_PER_FINDING"), default=False),
        supabase_url=_clean_env("SUPABASE_URL"),
        supabase_service_role_key=_clean_env("SUPABASE_SERVICE_ROLE_KEY"),
        storage_signed_url_ttl_seconds=_parse_positive_int(
            os.getenv("STORAGE_SIGNED_URL_TTL_SECONDS"),
            default=1800,
        ),
        device_token_pepper=_clean_env("DEVICE_TOKEN_PEPPER"),
        auth_require_device_token=parse_bool_env(
            os.getenv("AUTH_REQUIRE_DEVICE_TOKEN"),
            default=False,
        ),
        allow_legacy_device_id=parse_bool_env(
            os.getenv("ALLOW_LEGACY_DEVICE_ID"),
            default=True,
        ),
        local_media_signing_secret=_clean_env("LOCAL_MEDIA_SIGNING_SECRET"),
        allowed_origins=_parse_origins(os.getenv("ALLOWED_ORIGINS")),
        deposit_opportunity_cost_rate=_parse_rate(
            os.getenv("DEPOSIT_OPPORTUNITY_COST_RATE"),
            default=DEFAULT_OPPORTUNITY_COST_ANNUAL_RATE,
        ),
        local_db_path=Path(db_path_raw) if db_path_raw else (_BACKEND_DIR / ".local" / "kavach.db"),
        local_storage_dir=(
            Path(storage_dir_raw) if storage_dir_raw else (_BACKEND_DIR / ".local" / "storage")
        ),
        public_base_url=public_base_raw.rstrip("/") if public_base_raw else None,
        max_scan_pages=10,
    )
