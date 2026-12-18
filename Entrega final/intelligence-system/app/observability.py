"""OpenTelemetry/OpenInference hacia Phoenix. Costos calculados por Phoenix, no por la API."""

from __future__ import annotations

import asyncio
import json
import os
from functools import wraps
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from app.config import Settings

_provider: Any = None


def configure(settings: Settings) -> None:
    global _provider
    if not settings.observability_enabled or _provider is not None:
        return
    os.environ.setdefault("PHOENIX_WORKING_DIR", str(settings.storage_dir / "phoenix-client"))
    os.environ["NO_PROXY"] = ",".join(
        filter(None, [os.environ.get("NO_PROXY", ""), "localhost", "127.0.0.1", "::1"])
    )
    from phoenix.otel import register

    _provider = register(
        project_name=settings.phoenix_project_name,
        endpoint=settings.phoenix_endpoint,
        protocol="http/protobuf",
        auto_instrument=False,
        batch=True,
        verbose=False,
    )


def tracer():
    return trace.get_tracer("coder.modulo7", "1.0.0")


async def flush() -> None:
    if _provider is not None:
        await asyncio.to_thread(_provider.force_flush)


def llm_span(function):
    """Instrumenta cada llamada real, incluidos intentos de formato fallidos."""

    @wraps(function)
    async def wrapped(self, schema, system, payload, *, role, response_schema=None):
        before = len(self.calls)
        model = (
            self.settings.ollama_model
            if self.settings.provider == "ollama"
            else self.settings.openai_model
        )
        attributes = {
            "openinference.span.kind": "LLM",
            "llm.model_name": model,
            "llm.provider": self.settings.provider,
            "input.value": json.dumps({"role": role, "schema": schema.__name__}),
            "input.mime_type": "application/json",
        }
        with tracer().start_as_current_span(
            "llm." + role,
            attributes=attributes,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                result = await function(
                    self, schema, system, payload, role=role, response_schema=response_schema
                )
                span.set_attribute("output.value", result.model_dump_json())
                span.set_attribute("output.mime_type", "application/json")
                return result
            except Exception as error:
                span.set_status(Status(StatusCode.ERROR, type(error).__name__))
                raise
            finally:
                usage = self.calls[-1].get("usage") if len(self.calls) > before else None
                if usage:
                    for source, target in (
                        ("input_tokens", "prompt"),
                        ("output_tokens", "completion"),
                        ("total_tokens", "total"),
                    ):
                        span.set_attribute("llm.token_count." + target, usage[source])

    return wrapped


def node_span(name: str, function=None):
    if function is None:
        return lambda target: node_span(name, target)

    @wraps(function)
    async def wrapped(*args, **kwargs):
        with tracer().start_as_current_span(
            "agent." + name,
            attributes={"openinference.span.kind": "AGENT"},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                result = await function(*args, **kwargs)
                span.set_attribute(
                    "output.value",
                    result.model_dump_json()
                    if hasattr(result, "model_dump_json")
                    else name + " completed",
                )
                return result
            except Exception as error:
                if name != "human_approval":
                    span.set_status(Status(StatusCode.ERROR, type(error).__name__))
                raise

    return wrapped
