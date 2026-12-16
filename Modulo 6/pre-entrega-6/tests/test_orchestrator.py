from __future__ import annotations

import asyncio
import json

import pytest
from langchain_core.messages import AIMessage
from langgraph.errors import GraphRecursionError
from pydantic import ValidationError

from config import BASE_DIR, Settings, load_settings
from knowledge import initialize_knowledge, search
from main import DEMO_QUESTION, run_orchestration
from models import LiveModel
from state import Decision, Synthesis
from tests.fakes import (
    ScriptedModel,
    analysis_step,
    decision,
    research_step,
    successful_script,
    synthesis_step,
)
from tools import analysis_tools, calculate_report


def test_hierarchical_delegation_and_computed_synthesis(tmp_path):
    model = ScriptedModel(successful_script())
    trace = asyncio.run(
        run_orchestration(
            DEMO_QUESTION, Settings(storage_dir=tmp_path), model=model, mode="test_simulado"
        )
    )
    assert trace["status"] == "complete"
    assert [e["node"] for e in trace["events"]] == [
        "supervisor",
        "researcher",
        "supervisor",
        "analyst",
        "supervisor",
        "validation",
        "synthesize",
    ]
    assert "0.3200" in trace["answer"] and "empata" in trace["answer"]
    assert "conditional" not in trace["mermaid"]  # El diagrama describe nodos y rutas reales.
    assert "validation" in trace["mermaid"]


def test_specialists_receive_scoped_context(tmp_path):
    model = ScriptedModel(successful_script())
    asyncio.run(
        run_orchestration(
            DEMO_QUESTION, Settings(storage_dir=tmp_path), model=model, mode="test_simulado"
        )
    )
    for role, payload in model.inputs:
        if role in {"researcher", "analyst"}:
            assert "messages" not in payload and "contributions" not in payload
            assert "objective" not in payload  # Sólo subtarea + evidencia necesaria.
    analyst_payload = next(p for role, p in model.inputs if role == "analyst")
    assert analyst_payload["question"] == DEMO_QUESTION
    assert analyst_payload["available_datasets"] == {"modulo4-evaluacion": "experimento-modulo4"}


def test_premature_finish_is_rejected_then_refined(tmp_path):
    script = [decision("synthesize"), *successful_script()]
    trace = asyncio.run(
        run_orchestration(
            DEMO_QUESTION,
            Settings(storage_dir=tmp_path),
            model=ScriptedModel(script),
            mode="test_simulado",
        )
    )
    rejected = [e for e in trace["events"] if e["node"] == "validation" and not e["approved"]]
    assert rejected and trace["status"] == "complete"


def test_empty_search_can_be_refined(tmp_path):
    script = [decision("researcher"), research_step("zzzzsincoincidencias"), *successful_script()]
    trace = asyncio.run(
        run_orchestration(
            DEMO_QUESTION,
            Settings(storage_dir=tmp_path),
            model=ScriptedModel(script),
            mode="test_simulado",
        )
    )
    contributions = [e["contribution"] for e in trace["events"] if "contribution" in e]
    assert contributions[0]["error"]
    assert contributions[1]["agent"] == "researcher" and contributions[1]["revision"] == 2
    assert trace["status"] == "complete"


def test_updated_research_invalidates_previous_analysis(tmp_path):
    script = [
        decision("researcher"),
        research_step(),
        decision("analyst"),
        analysis_step(),
        decision("researcher"),
        research_step(),
        decision("synthesize"),
        decision("analyst"),
        analysis_step(),
        decision("synthesize"),
        synthesis_step(),
    ]
    trace = asyncio.run(
        run_orchestration(
            DEMO_QUESTION,
            Settings(storage_dir=tmp_path),
            model=ScriptedModel(script),
            mode="test_simulado",
        )
    )
    assert any("obsoleto" in " ".join(e.get("feedback", [])) for e in trace["events"])
    analysts = [
        e["contribution"]
        for e in trace["events"]
        if e.get("contribution", {}).get("agent") == "analyst"
    ]
    assert analysts[-1]["based_on_revision"] == 2
    assert trace["status"] == "complete"


def test_invalid_dataset_failure_returns_to_supervisor_without_exception_body(tmp_path):
    script = [
        decision("researcher"),
        research_step(),
        decision("analyst"),
        analysis_step("../../otro-modulo"),
        decision("analyst"),
        analysis_step(),
        decision("synthesize"),
        synthesis_step(),
    ]
    trace = asyncio.run(
        run_orchestration(
            DEMO_QUESTION,
            Settings(storage_dir=tmp_path),
            model=ScriptedModel(script),
            mode="test_simulado",
        )
    )
    failures = [
        e["contribution"] for e in trace["events"] if e.get("contribution", {}).get("error")
    ]
    assert failures[0]["error"] == "ValueError"
    assert trace["status"] == "complete"


def test_delegation_budget_stops_infinite_supervision(tmp_path):
    script = [
        decision("researcher"),
        research_step(),
        decision("researcher"),
        research_step(),
        decision("researcher"),
    ]
    trace = asyncio.run(
        run_orchestration(
            DEMO_QUESTION,
            Settings(storage_dir=tmp_path, max_delegations=2),
            model=ScriptedModel(script),
            mode="test_simulado",
        )
    )
    assert trace["status"] == "incomplete"
    assert trace["events"][-1]["node"] == "stop"
    assert sum(e["node"] == "researcher" for e in trace["events"]) == 2


def test_recursion_limit_stops_repeated_premature_synthesis(tmp_path):
    script = [decision("synthesize") for _ in range(20)]
    with pytest.raises(GraphRecursionError):
        asyncio.run(
            run_orchestration(
                DEMO_QUESTION,
                Settings(storage_dir=tmp_path, recursion_limit=8),
                model=ScriptedModel(script),
                mode="test_simulado",
            )
        )


def test_unknown_citations_prevent_complete_synthesis(tmp_path):
    script = successful_script()[:-1] + [
        synthesis_step(["fuente-inventada", "experimento-modulo4"])
    ]
    with pytest.raises(ValueError, match="no citó"):
        asyncio.run(
            run_orchestration(
                DEMO_QUESTION,
                Settings(storage_dir=tmp_path),
                model=ScriptedModel(script),
                mode="test_simulado",
            )
        )


def test_metrics_recomputed_from_original_rows_not_precalculated_average(tmp_path):
    data = json.loads((BASE_DIR / "data/evaluation_modulo4.json").read_text(encoding="utf-8"))
    data["averages"]["hybrid"]["precision_at_5"] = 0.99
    path = tmp_path / "metrics.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    report = asyncio.run(
        calculate_report(
            path,
            dataset_id="modulo4-evaluacion",
            source_id="experimento-modulo4",
            candidate="hybrid",
            baseline="semantic",
        )
    )
    assert report.questions == 5 and report.quality_equal
    assert report.precision_delta == pytest.approx(0)
    assert report.recall_delta == pytest.approx(0)
    assert report.latency_delta_ms == pytest.approx(-4.15666)
    assert next(m for m in report.methods if m.method == "hybrid").precision_at_5 == pytest.approx(
        0.32
    )


@pytest.mark.parametrize("damage", ["duplicate", "unpaired", "nan", "empty"])
def test_invalid_datasets_are_rejected(tmp_path, damage):
    data = json.loads((BASE_DIR / "data/evaluation_modulo4.json").read_text(encoding="utf-8"))
    if damage == "duplicate":
        data["rows"].append(data["rows"][0])
    elif damage == "unpaired":
        data["rows"].pop()
    elif damage == "nan":
        data["rows"][0]["precision_at_5"] = float("nan")
    else:
        data["rows"] = []
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        asyncio.run(
            calculate_report(
                path,
                dataset_id="modulo4-evaluacion",
                source_id="experimento-modulo4",
                candidate="hybrid",
                baseline="semantic",
            )
        )


def test_analysis_tool_restricts_dataset_access():
    tool = analysis_tools(BASE_DIR / "data", {})[0]
    with pytest.raises(ValueError, match="no autorizado"):
        asyncio.run(
            tool.ainvoke(
                {"dataset_id": "modulo4-evaluacion", "candidate": "hybrid", "baseline": "semantic"}
            )
        )


def test_search_uses_local_database_and_treats_query_as_data(tmp_path):
    async def scenario():
        path = tmp_path / "knowledge.sqlite"
        await initialize_knowledge(BASE_DIR / "data", path)
        await initialize_knowledge(BASE_DIR / "data", path)
        sources = await search(path, "semántica híbrida evaluación")
        assert len({s.source_id for s in sources}) == 3
        assert any(s.dataset_id == "modulo4-evaluacion" for s in sources)
        assert await search(path, '" OR 1=1; DROP TABLE sources; --') == []
        assert await search(path, "  ") == []
        assert len(await search(path, "evaluación")) > 0

    asyncio.run(scenario())


def test_router_does_not_accept_unknown_node_names():
    with pytest.raises(ValidationError):
        Decision(next_agent="shell", instruction="Ejecutar", reason="No permitido")


def test_explicit_simulation_label_required(tmp_path):
    with pytest.raises(ValueError, match="identificar"):
        asyncio.run(
            run_orchestration("Pregunta", Settings(storage_dir=tmp_path), model=ScriptedModel([]))
        )


def test_configuration_does_not_expose_credentials(monkeypatch):
    assert "TOKEN-PRIVADO" not in repr(Settings(api_key="TOKEN-PRIVADO"))
    monkeypatch.setenv("MAX_MODEL_CALLS", "TOKEN-PRIVADO")
    with pytest.raises(ValueError) as error:
        load_settings()
    assert "TOKEN-PRIVADO" not in str(error.value)


@pytest.mark.parametrize(
    "url", ["https://remote.example", "http://localhost@evil.example", "http://localhost/?key=x"]
)
def test_ollama_backend_stays_local(url):
    with pytest.raises(ValueError):
        Settings(ollama_base_url=url)


def test_model_call_budget_fails_before_contacting_backend():
    model = LiveModel(Settings(max_model_calls=4))
    model.calls.extend({"completed": True} for _ in range(4))
    with pytest.raises(ValueError, match="presupuesto de llamadas"):
        asyncio.run(model.generate(Decision, "Supervisor", {}, role="test"))


def test_input_budget_does_not_silently_drop_evidence():
    model = LiveModel(Settings(max_input_tokens=1000))
    with pytest.raises(ValueError, match="contexto"):
        asyncio.run(
            model.generate(Decision, "Supervisor", {"data": "contexto " * 5000}, role="test")
        )
    assert model.calls == []


@pytest.mark.parametrize("always_invalid", [False, True])
def test_invalid_model_output_gets_only_one_bounded_repair(always_invalid):
    invalid = {
        "explanation": "Un texto demasiado extenso debe rechazarse. " * 100,
        "recommendation": "Ampliar las preguntas antes de elegir una estrategia.",
        "citations": ["tecnica-recuperacion", "experimento-modulo4"],
    }
    valid = {
        **invalid,
        "explanation": "La búsqueda semántica usa embeddings y la híbrida fusiona rankings.",
    }

    class StubBackend:
        def __init__(self):
            self.count = 0

        def with_structured_output(self, *args, **kwargs):
            return self

        async def ainvoke(self, messages):
            self.count += 1
            parsed = invalid if always_invalid or self.count == 1 else valid
            return {
                "raw": AIMessage(
                    content="",
                    usage_metadata={"input_tokens": 10, "output_tokens": 10, "total_tokens": 20},
                ),
                "parsed": parsed,
                "parsing_error": None,
            }

    model = LiveModel(Settings())
    backend = StubBackend()
    model.llm = backend
    if always_invalid:
        with pytest.raises(ValidationError):
            asyncio.run(model.generate(Synthesis, "Resumen", {}, role="test"))
    else:
        result = asyncio.run(model.generate(Synthesis, "Resumen", {}, role="test"))
        assert result.explanation == valid["explanation"]
    assert backend.count == 2
    assert model.calls[0]["completed"] is False
    assert model.calls[0]["validation_errors"][0]["field"] == "explanation"
