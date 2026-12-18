"""Configuración independiente. El backend local predeterminado no requiere API key."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    provider: str = "ollama"
    ollama_model: str = "qwen2.5:3b"
    ollama_base_url: str = "http://localhost:11434"
    openai_model: str = "gpt-5.4-mini"
    api_key: str = field(default="", repr=False)
    max_delegations: int = 6
    recursion_limit: int = 24
    max_input_tokens: int = 5500
    max_model_calls: int = 16
    data_dir: Path = BASE_DIR / "data"
    storage_dir: Path = BASE_DIR / "storage"

    def __post_init__(self) -> None:
        if self.provider not in {"ollama", "openai"}:
            raise ValueError("MODEL_PROVIDER debe ser ollama u openai.")
        if not 2 <= self.max_delegations <= 10 or not 8 <= self.recursion_limit <= 40:
            raise ValueError("Límites de delegación o recursión fuera de rango.")
        if not 1000 <= self.max_input_tokens <= 5500 or not 4 <= self.max_model_calls <= 30:
            raise ValueError("Presupuesto de contexto o llamadas fuera de rango.")
        url = urlparse(self.ollama_base_url)
        if (
            url.scheme != "http"
            or url.hostname not in {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path not in {"", "/"}
        ):
            raise ValueError("Ollama debe usar una URL HTTP local sin credenciales.")


def load_settings() -> Settings:
    values = {**dotenv_values(BASE_DIR / ".env", interpolate=False), **os.environ}
    try:
        return Settings(
            provider=values.get("MODEL_PROVIDER") or "ollama",
            ollama_model=values.get("OLLAMA_MODEL") or "qwen2.5:3b",
            ollama_base_url=values.get("OLLAMA_BASE_URL") or "http://localhost:11434",
            openai_model=values.get("OPENAI_MODEL") or "gpt-5.4-mini",
            api_key=values.get("OPENAI_API_KEY") or "",
            max_delegations=int(values.get("MAX_DELEGATIONS") or "6"),
            recursion_limit=int(values.get("RECURSION_LIMIT") or "24"),
            max_input_tokens=int(values.get("MAX_INPUT_TOKENS") or "5500"),
            max_model_calls=int(values.get("MAX_MODEL_CALLS") or "16"),
        )
    except ValueError:
        raise ValueError("Configuración inválida en el .env del módulo 7.") from None
