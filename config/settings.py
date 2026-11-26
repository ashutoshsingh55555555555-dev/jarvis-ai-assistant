"""Application settings and configuration management for JARVIS."""

from __future__ import annotations
import os
from pathlib import Path
from typing import List, Set, Optional
from pydantic import Field, AliasChoices, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Determine base project directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Central configuration for JARVIS with environment variable loading."""

    # Assistant Profile
    assistant_name: str = Field(default="JARVIS", validation_alias="ASSISTANT_NAME")
    assistant_wake_word: str = Field(default="Hey Jarvis", validation_alias="ASSISTANT_WAKE_WORD")
    user_name: str = Field(default="Sir", validation_alias="USER_NAME")
    environment: str = Field(default="development", validation_alias="ENVIRONMENT")

    # LLM Settings
    llm_provider: str = Field(default="groq", validation_alias="LLM_PROVIDER")
    llm_api_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("LLM_API_KEY", "GROQ_API_KEY")
    )
    llm_base_url: Optional[str] = Field(default=None, validation_alias="LLM_BASE_URL")

    # Model Routing Settings
    general_model: str = Field(
        default="llama-3.3-70b-versatile",
        validation_alias=AliasChoices("GENERAL_MODEL", "LLM_MODEL")
    )
    fast_model: str = Field(default="llama-3.1-8b-instant", validation_alias="FAST_MODEL")
    vision_model: str = Field(default="llama-3.2-11b-vision-preview", validation_alias="VISION_MODEL")
    embedding_model: str = Field(default="all-MiniLM-L6-v2", validation_alias="EMBEDDING_MODEL")
    llm_fallback_provider: Optional[str] = Field(default=None, validation_alias="LLM_FALLBACK_PROVIDER")
    llm_fallback_model: Optional[str] = Field(default=None, validation_alias="LLM_FALLBACK_MODEL")

    # Vision System
    vision_enabled: bool = Field(default=False, validation_alias="VISION_ENABLED")
    vision_provider: str = Field(default="groq", validation_alias="VISION_PROVIDER")
    vision_api_key: Optional[str] = Field(default=None, validation_alias="VISION_API_KEY")

    # Voice System
    voice_enabled: bool = Field(default=False, validation_alias="VOICE_ENABLED")
    stt_provider: str = Field(default="system", validation_alias="STT_PROVIDER")
    stt_language: str = Field(default="auto", validation_alias="STT_LANGUAGE")
    stt_device_index: Optional[int] = Field(default=None, validation_alias="STT_DEVICE_INDEX")
    stt_sample_rate: int = Field(default=16000, validation_alias="STT_SAMPLE_RATE")
    stt_energy_threshold: int = Field(default=300, validation_alias="STT_ENERGY_THRESHOLD")
    stt_dynamic_energy: bool = Field(default=True, validation_alias="STT_DYNAMIC_ENERGY")
    stt_pause_threshold: float = Field(default=0.6, validation_alias="STT_PAUSE_THRESHOLD")
    stt_phrase_threshold: float = Field(default=0.25, validation_alias="STT_PHRASE_THRESHOLD")
    stt_non_speaking_duration: float = Field(default=0.3, validation_alias="STT_NON_SPEAKING_DURATION")
    voice_followup_window_sec: float = Field(default=4.5, validation_alias="VOICE_FOLLOWUP_WINDOW_SEC")
    tts_provider: str = Field(default="system_sapi", validation_alias="TTS_PROVIDER")
    tts_voice_rate: int = Field(default=180, validation_alias="TTS_VOICE_RATE")
    tts_voice_volume: float = Field(default=1.0, validation_alias="TTS_VOICE_VOLUME")
    health_check_cache_ttl_sec: float = Field(default=30.0, validation_alias="HEALTH_CHECK_CACHE_TTL_SEC")

    # Web Search
    web_search_provider: str = Field(default="duckduckgo", validation_alias="WEB_SEARCH_PROVIDER")
    web_search_api_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices("WEB_SEARCH_API_KEY", "TAVILY_API_KEY", "SERPAPI_API_KEY", "BRAVE_API_KEY")
    )
    web_search_timeout_sec: float = Field(default=6.0, validation_alias="WEB_SEARCH_TIMEOUT_SEC")
    web_search_max_results: int = Field(default=5, validation_alias="WEB_SEARCH_MAX_RESULTS")
    web_search_cache_ttl_sec: int = Field(default=600, validation_alias="WEB_SEARCH_CACHE_TTL_SEC")

    # Browser Automation
    browser_automation_enabled: bool = Field(default=False, validation_alias="BROWSER_AUTOMATION_ENABLED")
    browser_headless: bool = Field(default=False, validation_alias="BROWSER_HEADLESS")

    # Memory System
    memory_enabled: bool = Field(default=True, validation_alias="MEMORY_ENABLED")
    vector_memory_enabled: bool = Field(default=True, validation_alias="VECTOR_MEMORY_ENABLED")
    long_term_memory_path: str = Field(default="data/memory/long_term.json", validation_alias="LONG_TERM_MEMORY_PATH")
    conversation_store_path: str = Field(default="data/conversations", validation_alias="CONVERSATION_STORE_PATH")
    max_conversation_history: int = Field(default=30, validation_alias="MAX_CONVERSATION_HISTORY")
    max_memory_facts: int = Field(default=100, validation_alias="MAX_MEMORY_FACTS")

    # Security & Sandboxing
    allowed_directories_raw: str = Field(
        default="",
        validation_alias="ALLOWED_DIRECTORIES"
    )
    allowed_apps_raw: str = Field(
        default="notepad.exe,calc.exe,chrome.exe,code.cmd,msedge.exe",
        validation_alias="ALLOWED_APPS"
    )
    confirmation_policy: str = Field(default="HIGH_RISK", validation_alias="CONFIRMATION_POLICY")
    allow_permanent_delete: bool = Field(default=False, validation_alias="ALLOW_PERMANENT_DELETE")
    enable_arbitrary_shell: bool = Field(default=False, validation_alias="ENABLE_ARBITRARY_SHELL")
    privacy_mode: bool = Field(default=False, validation_alias="PRIVACY_MODE")

    # Logging & Paths
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    audit_log_path: str = Field(default="data/logs/audit.log", validation_alias="AUDIT_LOG_PATH")
    app_log_path: str = Field(default="data/logs/jarvis.log", validation_alias="APP_LOG_PATH")

    # Paths resolved relative to project root
    project_root: Path = PROJECT_ROOT

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    )

    @field_validator("confirmation_policy")
    @classmethod
    def validate_confirmation_policy(cls, v: str) -> str:
        valid_policies = {"SAFE", "LOW_RISK", "HIGH_RISK", "CRITICAL"}
        val = v.upper().strip()
        if val not in valid_policies:
            return "HIGH_RISK"
        return val

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        val = v.upper().strip()
        if val not in valid_levels:
            return "INFO"
        return val

    def get_allowed_directories(self) -> List[Path]:
        """Returns validated, resolved paths of permitted directories."""
        dirs: List[Path] = []
        # Always include project scratch/data directory for safe workspace operations
        safe_data_dir = (self.project_root / "data").resolve()
        dirs.append(safe_data_dir)

        if self.allowed_directories_raw:
            parts = [p.strip() for p in self.allowed_directories_raw.split(",") if p.strip()]
            for part in parts:
                try:
                    p = Path(part).expanduser().resolve()
                    dirs.append(p)
                except Exception:
                    continue
        return dirs

    def get_allowed_apps(self) -> Set[str]:
        """Returns set of approved application executables (lowercased)."""
        apps: Set[str] = set()
        if self.allowed_apps_raw:
            parts = [p.strip().lower() for p in self.allowed_apps_raw.split(",") if p.strip()]
            apps.update(parts)
        return apps

    def resolve_path(self, relative_or_absolute: str | Path) -> Path:
        """Resolves path relative to project root if not absolute."""
        p = Path(relative_or_absolute)
        if p.is_absolute():
            return p.resolve()
        return (self.project_root / p).resolve()

    def is_api_key_present(self) -> bool:
        """Returns True if a non-empty, non-placeholder API key is configured."""
        if not self.llm_api_key:
            return False
        val = self.llm_api_key.strip()
        if len(val) <= 5:
            return False
        val_lower = val.lower()
        placeholders = {
            "your_groq_api_key_here",
            "your_api_key_here",
            "your_key_here",
            "<user-provided-secret>",
            "<your-api-key>",
            "gsk_your_key_here",
            "paste_your_key_here"
        }
        if val_lower in placeholders or val.startswith("<") or "placeholder" in val_lower:
            return False
        return True


_cached_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Returns singleton settings instance."""
    global _cached_settings
    if _cached_settings is None:
        _cached_settings = Settings()
    return _cached_settings


def reload_settings() -> Settings:
    """Reloads settings from environment and returns new instance."""
    global _cached_settings
    _cached_settings = Settings()
    return _cached_settings
