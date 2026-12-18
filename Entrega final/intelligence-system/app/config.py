"""Configuración de la API, sin exponer secretos en repr, respuestas ni trazas."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6387/0")
    redis_prefix: str = Field(default="coder:final", pattern=r"^[a-zA-Z0-9:_-]{1,60}$")
    api_key: SecretStr = SecretStr("")
    approval_key: SecretStr = SecretStr("")
    model_provider: str = "ollama"
    ollama_model: str = "qwen2.5:3b"
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-5.4-mini"
    phoenix_endpoint: str = "http://127.0.0.1:6006/v1/traces"
    phoenix_project_name: str = "coder-intelligence-final"
    observability_enabled: bool = True
    worker_concurrency: int = Field(default=1, ge=1, le=4)
    job_timeout_seconds: int = Field(default=900, ge=30, le=1800)
    lease_seconds: int = Field(default=60, ge=10, le=300)
    max_attempts: int = Field(default=3, ge=1, le=5)
    api_port: int = Field(default=8078, ge=1024, le=65535)
    storage_dir: Path = ROOT / "storage"
    reports_dir: Path = ROOT / "reports"
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_revision: str = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
    embedding_cache_dir: Path = ROOT / ".cache/huggingface"
    knowledge_dir: Path = ROOT / "data/knowledge"
    embedding_dimension: int = Field(default=384, ge=1, le=4096)
    embedding_offline: bool = False
    chunk_tokens: int = Field(default=220, ge=64, le=450)
    rag_top_k: int = Field(default=3, ge=2, le=5)
    rrf_k: int = Field(default=60, ge=1)
    rag_min_cosine: float = Field(default=0.84, ge=0, le=1)


def load_settings() -> Settings:
    values = {**dotenv_values(ROOT / ".env", interpolate=False), **os.environ}
    names = set(Settings.model_fields) - {"storage_dir", "reports_dir"}
    return Settings(**{name: values[name.upper()] for name in names if name.upper() in values})
