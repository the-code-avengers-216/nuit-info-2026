"""Application settings, read from environment variables and an optional `.env` file.

Secrets (API keys) are held as SecretStr so they never end up in logs or API responses.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,  # "KEY=" in .env means "use the default", not an empty value
    )

    app_name: str = "DocAgent"
    app_version: str = "1.0.0"
    log_level: str = "INFO"

    # ----- LLM provider ---------------------------------------------------
    # auto: Groq if GROQ_API_KEY is set, else OpenAI-compatible if its key/base URL is set, else mock.
    llm_provider: Literal["auto", "groq", "openai_compatible", "mock"] = "auto"

    groq_api_key: SecretStr | None = None
    groq_base_url: str | None = None  # empty -> SDK default (https://api.groq.com)
    groq_model: str | None = None  # pick one from Settings > Models or `GET /openai/v1/models`

    openai_compat_api_key: SecretStr | None = None
    openai_compat_base_url: str | None = None  # e.g. https://api.openai.com/v1, http://localhost:11434/v1
    openai_compat_model: str | None = None

    # json_object works on every chat model; json_schema (strict) only on models that support it.
    llm_structured_output: Literal["json_object", "json_schema"] = "json_object"
    llm_timeout_s: float = 45.0
    llm_max_retries: int = 3
    llm_max_retry_wait_s: float = 10.0  # longer waits asked by the provider (429) -> fall back at once
    llm_temperature: float = 0.2
    # Minimum output budget per call (agents may ask for more). Reasoning models (gpt-oss, qwen3) spend part of it
    # on hidden reasoning: raise it if answers come back cut off.
    llm_max_completion_tokens: int = 2048
    # Optional, sent only when set: low | medium | high for openai/gpt-oss-*, none | default for qwen3 on Groq.
    llm_reasoning_effort: str | None = None
    llm_max_context_chars: int = 24000  # document text sent per call; larger docs go through retrieval

    # ----- Storage ----------------------------------------------------------
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str | None = None  # default: sqlite file in data_dir
    static_dir: Path = BACKEND_DIR / "static"  # built frontend (Docker image)
    demo_dir: Path = REPO_DIR / "demo"
    kb_extra_dir: Path | None = None  # optional folder with extra knowledge-base JSON files

    # ----- Uploads & privacy -----------------------------------------------
    max_upload_mb: int = 15
    max_pdf_pages: int = 300
    max_docx_uncompressed_mb: int = 80
    document_retention_hours: int = 72  # 0 = keep until deleted by the user
    provider_zero_data_retention: bool = False  # set true once ZDR is enabled in the provider console

    # ----- Retrieval ----------------------------------------------------------
    rag_embeddings: Literal["auto", "off"] = "auto"

    # ----- Knowledge base ---------------------------------------------------
    kb_fact_cutoff: date = date(2026, 6, 30)

    # ----- Web ------------------------------------------------------------------
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    # Sites allowed to show DocAgent in an <iframe> (e.g. the Open Space museum), comma-separated origins.
    # Empty = same origin only.
    frame_ancestors: str = ""

    @property
    def frame_ancestor_list(self) -> list[str]:
        return [o.strip() for o in self.frame_ancestors.split(",") if o.strip()]

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'docagent.db').as_posix()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
