"""Backend estructurado por rol, con presupuesto y uso observable de tokens."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.messages.utils import count_tokens_approximately
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from langsmith import tracing_context
from pydantic import BaseModel, SecretStr, ValidationError

from app.observability import llm_span
from app.orchestrator.config import Settings


class StructuredModel(Protocol):
    async def generate[T: BaseModel](
        self,
        schema: type[T],
        system: str,
        payload: dict[str, Any],
        *,
        role: str,
        response_schema: dict[str, Any] | None = None,
    ) -> T: ...


class LiveModel:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.calls: list[dict[str, Any]] = []
        if settings.provider == "ollama":
            self.llm: Any = ChatOllama(
                model=settings.ollama_model,
                base_url=settings.ollama_base_url,
                temperature=0,
                num_ctx=8192,
                num_predict=800,
                client_kwargs={"timeout": 90, "trust_env": False},
            )
        else:
            if not settings.api_key.strip():
                raise ValueError("Falta OPENAI_API_KEY en el .env local del módulo 7.")
            self.llm = ChatOpenAI(
                model=settings.openai_model,
                api_key=SecretStr(settings.api_key),
                base_url="https://api.openai.com/v1",
                reasoning_effort="none",
                max_completion_tokens=1100,
                max_retries=1,
                timeout=60,
            )

    async def generate[T: BaseModel](
        self,
        schema: type[T],
        system: str,
        payload: dict[str, Any],
        *,
        role: str,
        response_schema: dict[str, Any] | None = None,
    ) -> T:
        current_payload = payload
        for attempt in range(2):
            try:
                return await self._generate_once(
                    schema, system, current_payload, role=role, response_schema=response_schema
                )
            except ValidationError as error:
                rules = [
                    {"field": ".".join(str(part) for part in item["loc"]), "rule": item["type"]}
                    for item in error.errors()
                ]
                self.calls[-1]["validation_errors"] = rules
                if attempt:
                    raise
                current_payload = {
                    **payload,
                    "output_validation_feedback": rules,
                    "correction": "Regenerá el JSON con textos breves. "
                    "Respetá los límites de longitud, las reglas y las enumeraciones.",
                }
        raise ValueError("No se pudo validar la respuesta estructurada.")

    @llm_span
    async def _generate_once[T: BaseModel](
        self,
        schema: type[T],
        system: str,
        payload: dict[str, Any],
        *,
        role: str,
        response_schema: dict[str, Any] | None = None,
    ) -> T:
        if len(self.calls) >= self.settings.max_model_calls:
            raise ValueError("Se alcanzó el presupuesto de llamadas al modelo.")
        output_schema = response_schema or schema.model_json_schema()
        messages = [
            SystemMessage(
                content=system
                + "\nRequired output JSON schema:\n"
                + json.dumps(output_schema, ensure_ascii=False)
            ),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ]
        estimate = (
            count_tokens_approximately(messages)
            + len(json.dumps(output_schema, ensure_ascii=False)) / 3
        )
        if estimate > self.settings.max_input_tokens:
            raise ValueError("El contexto del rol excede el presupuesto permitido.")
        call: dict[str, Any] = {
            "role": role,
            "estimated_input_tokens": round(estimate),
            "completed": False,
        }
        self.calls.append(call)
        with tracing_context(enabled=False):
            async with asyncio.timeout(90):
                response = await self.llm.with_structured_output(
                    output_schema,
                    method="json_schema",
                    include_raw=True,
                ).ainvoke(messages)
        raw = response["raw"]
        call["usage"] = raw.usage_metadata
        if (
            raw.response_metadata.get("done_reason") == "length"
            or raw.response_metadata.get("finish_reason") == "length"
        ):
            raise ValueError("Respuesta del modelo truncada.")
        if response.get("parsing_error") or response.get("parsed") is None:
            raise ValueError("El modelo no devolvió el contrato JSON esperado.")
        parsed = schema.model_validate(response["parsed"])
        call["completed"] = True
        return parsed
