"""Doble de prueba explícito. NO es un LLM ni demuestra autonomía semántica."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableConfig

Response = AIMessage | Callable[[list[BaseMessage]], AIMessage]


class ScriptedModel:
    def __init__(self, responses: Sequence[Response]) -> None:
        self.responses = iter(responses)
        self.inputs: list[list[BaseMessage]] = []

    async def ainvoke(
        self, messages: list[BaseMessage], config: RunnableConfig | None = None
    ) -> AIMessage:
        self.inputs.append(list(messages))
        response = next(self.responses)
        return response(messages) if callable(response) else response


def action(name: str, args: dict[str, object], call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])
