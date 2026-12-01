"""Rutas propias del proyecto y configuración validada, sin leer otros módulos."""

import logging
import os
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, model_validator

BASE_DIR = Path(__file__).resolve().parent

# Todas las descargas y caches de ESTE proceso quedan dentro del proyecto.
# No se usan tokens de Hugging Face ni inferencia cloud.
os.environ["HF_HOME"] = str(BASE_DIR / ".cache" / "huggingface")
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    data_dir: Path = BASE_DIR / "data"
    persist_dir: Path = BASE_DIR / "vectorstore"
    embedding_model: str = "intfloat/multilingual-e5-small"
    chunk_size: int = Field(default=500, ge=500)
    chunk_overlap: int = 50
    top_k: int = Field(default=4, ge=3, le=5)
    collection_name: str = Field(default="documentos_tecnicos", pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{2,62}$")
    llm_provider: str = "ollama"
    ollama_model: str = "qwen2.5:3b"
    ollama_base_url: str = "http://localhost:11434"
    ollama_num_ctx: int = Field(default=4096, ge=512)
    ollama_num_predict: int = Field(default=768, ge=1)
    log_level: str = "INFO"

    @model_validator(mode="after")
    def validar(self):
        if self.chunk_overlap != 50 or self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP debe ser 50 y menor que CHUNK_SIZE.")
        if self.ollama_num_predict + 64 >= self.ollama_num_ctx:
            raise ValueError("La ventana debe dejar espacio para prompt, respuesta y margen de 64 tokens.")
        if self.llm_provider != "ollama":
            raise ValueError("Solo se admite Ollama local; no hay proveedores pagos habilitados.")
        url = urlparse(self.ollama_base_url)
        if url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("OLLAMA_BASE_URL debe apuntar a un servidor HTTP local.")
        if url.username or url.password or url.query or url.fragment or url.path not in {"", "/"}:
            raise ValueError("La URL local no debe contener credenciales, rutas o parámetros.")
        if ":cloud" in self.ollama_model or "cloud" in self.ollama_model.lower():
            raise ValueError("Solo se admiten modelos descargados localmente, sin cloud.")
        if not self.embedding_model.strip():
            raise ValueError("EMBEDDING_MODEL no puede estar vacío.")
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL inválido.")
        return self


def load_settings() -> Settings:
    valores = {**os.environ, **dotenv_values(BASE_DIR / ".env", interpolate=False)}
    nombres = ("EMBEDDING_MODEL", "CHUNK_SIZE", "CHUNK_OVERLAP", "TOP_K",
               "COLLECTION_NAME", "LLM_PROVIDER", "OLLAMA_MODEL", "OLLAMA_BASE_URL", "LOG_LEVEL",
               "OLLAMA_NUM_CTX", "OLLAMA_NUM_PREDICT")
    # OPENAI_API_KEY figura únicamente como plantilla; no se lee ni utiliza.
    return Settings(**{nombre.lower(): valores[nombre] for nombre in nombres if nombre in valores})


def setup_logging(settings: Settings):
    logging.basicConfig(level=settings.log_level, format="%(levelname)s %(name)s: %(message)s")
    # Las bibliotecas HTTP no deben mostrar cuerpos, URLs de descarga ni prompts.
    for nombre in ("httpx", "httpcore", "httpx2", "httpcore2", "huggingface_hub"):
        logging.getLogger(nombre).setLevel(logging.WARNING)
