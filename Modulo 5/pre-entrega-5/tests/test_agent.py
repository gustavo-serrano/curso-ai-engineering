from __future__ import annotations

import asyncio
import json
import subprocess
import sys

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.errors import GraphRecursionError

from agent import SYSTEM_PROMPT, agent_session, bounded_history, build_graph, create_model
from config import BASE_DIR, Settings, load_settings
from database import initialize_database
from execution import public_message, run_config, run_turn
from tests.scenarios import memory, multistep, recovery
from tests.scripted import ScriptedModel, action
from tools import make_tools


def test_dependent_tool_calls_and_real_sqlite(tmp_path):
    trace = asyncio.run(multistep(Settings(storage_dir=tmp_path)))
    assert trace["completed"]
    assert trace["tool_calls_count"] == 2
    assert [e["node"] for e in trace["events"]] == [
        "input",
        "model",
        "tools",
        "model",
        "tools",
        "model",
    ]
    assert "14.500" in trace["answer"]
    assert (tmp_path / "checkpoints.sqlite").is_file()


def test_memory_survives_connection_close_and_other_thread_is_isolated(tmp_path):
    async def scenario():
        settings = Settings(storage_dir=tmp_path)
        await multistep(settings)
        trace = await memory(settings)
        assert "14/12/2026" in trace["answer"]
        fresh = ScriptedModel([AIMessage(content="¿De qué cliente querés saber el último pedido?")])
        async with agent_session(settings, model=fresh) as graph:
            await run_turn(graph, "¿Y el último?", thread_id="nuevo", mode="test")
        assert len(fresh.inputs[0]) == 2  # system + pregunta nueva; no otros hilos.

    asyncio.run(scenario())


def test_memory_survives_a_new_python_process(tmp_path):
    script = BASE_DIR / "tests" / "process_memory.py"
    for stage in ("write", "read"):
        process = subprocess.run(
            [sys.executable, str(script), str(tmp_path), stage],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert process.returncode == 0, process.stderr
        assert "OK" in process.stdout


def test_business_error_returns_to_model_and_can_be_corrected(tmp_path):
    trace = asyncio.run(recovery(Settings(storage_dir=tmp_path)))
    assert trace["tool_calls_count"] == 3
    observations = [json.loads(e["content"]) for e in trace["events"] if e["role"] == "tool"]
    assert observations[0]["error"]["code"] == "PEDIDO_NO_ENCONTRADO"
    assert observations[-1]["pedido_id"] == "P-1003"
    assert "enviado" in trace["answer"]


def test_ambiguous_result_can_return_a_clarification(tmp_path):
    async def scenario():
        model = ScriptedModel(
            [
                action("buscar_cliente", {"nombre": "Ana"}, "buscar-ana"),
                AIMessage(content="¿Te referís a Ana López o a Ana Torres?"),
            ]
        )
        async with agent_session(Settings(storage_dir=tmp_path), model=model) as graph:
            trace = await run_turn(
                graph, "¿Cuántos pedidos tiene Ana?", thread_id="ambiguo", mode="test"
            )
        observation = json.loads(model.inputs[1][-1].content)
        assert observation["requiere_aclaracion"] is True
        assert len(observation["clientes"]) == 2
        assert trace["tool_calls_count"] == 1
        assert "Torres" in trace["answer"]

    asyncio.run(scenario())


def test_greeting_needs_no_tool(tmp_path):
    async def scenario():
        async with agent_session(
            Settings(storage_dir=tmp_path), model=ScriptedModel([AIMessage(content="¡Hola!")])
        ) as graph:
            trace = await run_turn(graph, "Hola", thread_id="saludo", mode="test")
            assert trace["tool_calls_count"] == 0

    asyncio.run(scenario())


def test_unexpected_tool_exception_is_an_observation_without_secret(tmp_path):
    @tool
    async def consultar() -> str:
        """Consulta un servicio de prueba que está temporalmente indisponible."""
        raise RuntimeError("TOKEN-PRIVADO-NO-EXPORTAR")

    async def scenario():
        model = ScriptedModel(
            [
                action("consultar", {}, "error-1"),
                AIMessage(content="No pude consultar el servicio. ¿Querés intentar más tarde?"),
            ]
        )
        async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "errors.sqlite")) as saver:
            graph = build_graph(model, [consultar], saver)
            trace = await run_turn(graph, "Consultá", thread_id="error", mode="test")
        assert "TOKEN-PRIVADO" not in json.dumps(trace)
        assert json.loads(model.inputs[1][-1].content)["ok"] is False
        assert trace["completed"]

    asyncio.run(scenario())


def test_invalid_tool_arguments_are_returned_to_model(tmp_path):
    async def scenario():
        model = ScriptedModel(
            [
                action("buscar_pedidos", {"cliente_id": -1}, "invalid-1"),
                AIMessage(content="Necesito un ID de cliente positivo. ¿Cuál es?"),
            ]
        )
        async with agent_session(Settings(storage_dir=tmp_path), model=model) as graph:
            trace = await run_turn(graph, "Cliente -1", thread_id="invalido", mode="test")
        assert isinstance(model.inputs[1][-1], ToolMessage)
        assert json.loads(model.inputs[1][-1].content)["ok"] is False
        assert trace["tool_calls_count"] == 1

    asyncio.run(scenario())


def test_recursion_limit_stops_a_loop_and_prevents_broken_thread_reuse(tmp_path):
    async def scenario():
        model = ScriptedModel(
            [action("buscar_pedidos", {"cliente_id": 102}, f"loop-{i}") for i in range(10)]
        )
        async with agent_session(Settings(storage_dir=tmp_path), model=model) as graph:
            with pytest.raises(GraphRecursionError):
                await run_turn(graph, "Consulta", thread_id="loop", recursion_limit=4, mode="test")
            assert len(model.inputs) <= 4
            with pytest.raises(ValueError, match="inconclusa"):
                await run_turn(graph, "Otra consulta", thread_id="loop", mode="test")

    asyncio.run(scenario())


def test_history_prunes_complete_turns_without_orphan_tool_messages(tmp_path):
    async def scenario():
        settings = Settings(storage_dir=tmp_path, max_context_tokens=600)
        first = ScriptedModel(
            [
                action("buscar_pedidos", {"cliente_id": 102}, "old-call"),
                AIMessage(content="Respuesta " * 120),
            ]
        )
        async with agent_session(settings, model=first) as graph:
            await run_turn(graph, "Texto " * 100, thread_id="largo", mode="test")
        second = ScriptedModel([AIMessage(content="Respuesta nueva.")])
        async with agent_session(settings, model=second) as graph:
            await run_turn(graph, "Nueva pregunta " * 90, thread_id="largo", mode="test")
            snapshot = await graph.aget_state(run_config("largo", 10))
        assert all(not isinstance(m, ToolMessage) for m in second.inputs[0])
        assert sum(isinstance(m, HumanMessage) for m in snapshot.values["messages"]) == 1
        assert len(second.inputs[0]) == 2

    asyncio.run(scenario())


def test_single_oversized_turn_fails_without_sending_to_model():
    with pytest.raises(ValueError, match="excede"):
        bounded_history([HumanMessage(content="exceso " * 3000)], 600)
    recent = [HumanMessage(content="Hola"), AIMessage(content="Buen día")]
    assert bounded_history(recent, 6000) == recent
    assert SYSTEM_PROMPT


def test_tool_data_distinguishes_empty_and_missing_clients(tmp_path):
    async def scenario():
        path = tmp_path / "pedidos.sqlite"
        await initialize_database(path)
        await initialize_database(path)  # La siembra no duplica pedidos.
        tools = {t.name: t for t in make_tools(path)}
        query = tools["buscar_pedidos"]
        valid = json.loads(await query.ainvoke({"cliente_id": 102}))
        assert (valid["cantidad"], valid["total_centavos"]) == (3, 1450000)
        empty = json.loads(await query.ainvoke({"cliente_id": 105}))
        assert empty["ok"] and empty["cantidad"] == 0 and empty["ultimo_pedido_id"] is None
        missing = json.loads(await query.ainvoke({"cliente_id": 999}))
        assert missing["ok"] is False
        injection = json.loads(await tools["buscar_cliente"].ainvoke({"nombre": "' OR 1=1 --"}))
        assert injection["clientes"] == []

    asyncio.run(scenario())


def test_openai_binding_can_be_constructed_without_network():
    settings = Settings(api_key="test-local-no-real-key")
    bound = create_model(settings, make_tools(BASE_DIR / "unused.sqlite"))
    assert bound.kwargs["tool_choice"] == "auto"
    assert bound.kwargs["parallel_tool_calls"] is False
    assert len(bound.kwargs["tools"]) == 3


def test_trace_excludes_provider_metadata():
    message = AIMessage(
        content="Respuesta",
        additional_kwargs={"private": "NO-EXPORTAR"},
        response_metadata={"header": "NO-EXPORTAR"},
    )
    assert public_message(message) == {"role": "ai", "content": "Respuesta"}
    assert "api_key" not in repr(Settings(api_key="NO-EXPORTAR"))


@pytest.mark.parametrize("thread_id,limit", [("", 10), ("   ", 10), ("ok", 0), ("ok", 51)])
def test_invalid_execution_settings(thread_id, limit):
    with pytest.raises(ValueError):
        run_config(thread_id, limit)


def test_configuration_precedence_and_missing_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("RECURSION_LIMIT", "8")
    settings = load_settings()
    assert settings.recursion_limit == 8
    with pytest.raises(ValueError, match="Falta"):
        settings.require_key()
    monkeypatch.setenv("RECURSION_LIMIT", "TOKEN-NO-EXPORTAR")
    with pytest.raises(ValueError) as error:
        load_settings()
    assert "TOKEN-NO-EXPORTAR" not in str(error.value)


def test_provider_request_contract_with_simulated_http(tmp_path, monkeypatch):
    """Ejecuta el SDK real contra HTTP simulado. No comprueba el servicio ni la autonomía."""
    from langchain_openai import ChatOpenAI

    import agent

    requests = []

    def handle(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert request.url.host == "api.openai.com"
        assert payload["tool_choice"] == "auto"
        assert payload["parallel_tool_calls"] is False
        assert payload["reasoning_effort"] == "none"
        assert payload["max_completion_tokens"] == 700
        if len(requests) == 1:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "http-1",
                        "type": "function",
                        "function": {
                            "name": "buscar_pedidos",
                            "arguments": '{"cliente_id":102}',
                        },
                    }
                ],
            }
            reason = "tool_calls"
        else:
            assert payload["messages"][-1]["role"] == "tool"
            assert json.loads(payload["messages"][-1]["content"])["cantidad"] == 3
            message = {"role": "assistant", "content": "Son 3 pedidos por ARS $14.500."}
            reason = "stop"
        return httpx.Response(
            200,
            json={
                "id": "mock-completion",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-5.4-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": reason,
                    }
                ],
            },
        )

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:

            def factory(**kwargs):
                return ChatOpenAI(**kwargs, http_async_client=client)

            monkeypatch.setattr(agent, "ChatOpenAI", factory)
            settings = Settings(api_key="test-local-no-real-key", storage_dir=tmp_path)
            async with agent_session(settings) as graph:
                trace = await run_turn(
                    graph, "Resumen del cliente 102", thread_id="http", mode="test_http_simulado"
                )
            assert len(requests) == 2
            assert trace["tool_calls_count"] == 1
            assert "14.500" in trace["answer"]

    asyncio.run(scenario())


def test_truncated_model_response_is_not_exported_as_complete(tmp_path):
    async def scenario():
        model = ScriptedModel(
            [
                AIMessage(
                    content="Respuesta incompleta", response_metadata={"finish_reason": "length"}
                )
            ]
        )
        async with agent_session(Settings(storage_dir=tmp_path), model=model) as graph:
            with pytest.raises(ValueError, match="no completó"):
                await run_turn(graph, "Consulta", thread_id="cortado", mode="test")

    asyncio.run(scenario())


def test_demo_orchestration_with_scripted_model_and_real_sqlite(tmp_path, monkeypatch):
    """Comprueba la demo completa sin ejecutar el proveedor ni atribuirle decisiones simuladas."""
    from contextlib import asynccontextmanager

    import demo
    from tests.scenarios import after_error, final_answer, last_detail, memory_answer

    models = iter(
        [
            ScriptedModel(
                [
                    action("buscar_pedidos", {"cliente_id": 102}, "demo-summary"),
                    last_detail,
                    final_answer,
                ]
            ),
            ScriptedModel(
                [
                    memory_answer,
                    action("detalle_pedido", {"pedido_id": "P-9999"}, "demo-error"),
                    after_error,
                    last_detail,
                    final_answer,
                ]
            ),
        ]
    )

    @asynccontextmanager
    async def session(settings):
        async with agent_session(settings, model=next(models)) as graph:
            yield graph

    async def simulated_turn(*args, **kwargs):
        return await run_turn(*args, **kwargs, mode="test_demo_simulada")

    monkeypatch.setattr(demo, "load_settings", lambda: Settings(storage_dir=tmp_path / "storage"))
    monkeypatch.setattr(demo, "agent_session", session)
    monkeypatch.setattr(demo, "run_turn", simulated_turn)
    monkeypatch.setattr(demo, "BASE_DIR", tmp_path)
    asyncio.run(demo.main())
    for name in ("multistep_real", "memoria_real", "recuperacion_real"):
        trace = json.loads((tmp_path / "artifacts" / f"{name}.json").read_text(encoding="utf-8"))
        assert trace["mode"] == "test_demo_simulada" and trace["completed"]
