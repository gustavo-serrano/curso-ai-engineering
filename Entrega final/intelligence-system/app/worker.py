"""Worker separado. Redis Streams conserva trabajos y permite recuperar consumidores caídos."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from uuid import uuid4

from langchain_core.messages import HumanMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.types import Command, Overwrite
from langsmith import tracing_context
from opentelemetry.trace import Status, StatusCode
from redis.asyncio import Redis

from app.checkpoints import RedisCheckpointSaver
from app.config import ROOT, load_settings
from app.graph import build_graph
from app.observability import configure, flush, tracer
from app.orchestrator.config import Settings as AgentSettings
from app.orchestrator.models import LiveModel
from app.rag import HybridRetriever
from app.store import JobStore, now

logger = logging.getLogger("worker")


class Worker:
    def __init__(self, store: JobStore, *, model_factory=None):
        self.store = store
        self.settings = store.settings
        self.redis = store.redis
        self.consumer = "worker-" + uuid4().hex
        self.model_factory = model_factory or LiveModel
        self.retriever = HybridRetriever(self.settings)
        self.agent_settings = AgentSettings(
            provider=self.settings.model_provider,
            ollama_model=self.settings.ollama_model,
            ollama_base_url=self.settings.ollama_base_url,
            openai_model=self.settings.openai_model,
            api_key=self.settings.openai_api_key.get_secret_value(),
            data_dir=ROOT / "data",
            storage_dir=self.settings.storage_dir,
        )

    async def prepare(self):
        await self.store.setup()
        await self.retriever.prepare()

    async def heartbeat(self, message_id: str, lock: str, token: str):
        while True:
            await asyncio.sleep(self.settings.lease_seconds / 3)
            await self.redis.eval(
                "if redis.call('GET',KEYS[1])==ARGV[1] then "
                "return redis.call('EXPIRE',KEYS[1],ARGV[2]) else return 0 end",
                1,
                lock,
                token,
                self.settings.lease_seconds,
            )
            await self.redis.xclaim(
                self.store.stream,
                self.store.group,
                self.consumer,
                min_idle_time=0,
                message_ids=[message_id],
                justid=True,
            )

    async def process_message(self, message_id: str, fields: dict):
        job_id = fields["job_id"]
        lock = self.store.prefix + ":lock:" + job_id
        token = uuid4().hex
        if not await self.redis.set(lock, token, nx=True, ex=self.settings.lease_seconds):
            return
        heartbeat = asyncio.create_task(self.heartbeat(message_id, lock, token))
        try:
            job = await self.store.get(job_id)
            if job is None or job.status in {"DONE", "FAILED", "REJECTED", "WAITING_APPROVAL"}:
                await self.redis.xack(self.store.stream, self.store.group, message_id)
                return
            if job.attempts >= self.settings.max_attempts:
                await self.store.update(
                    job_id, status="FAILED", error="RECOVERY_LIMIT", finished_at=now()
                )
            else:
                try:
                    async with asyncio.timeout(self.settings.job_timeout_seconds):
                        await self.execute(job_id)
                except asyncio.CancelledError:
                    raise  # No ACK: otro consumidor recuperará el checkpoint y el mensaje.
                except Exception as error:
                    await self.store.update(
                        job_id, status="FAILED", error=type(error).__name__, finished_at=now()
                    )
                    logger.error("job %s failed: %s", job_id, type(error).__name__)
            await self.redis.xack(self.store.stream, self.store.group, message_id)
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat
            await self.redis.eval(
                "if redis.call('GET',KEYS[1])==ARGV[1] then "
                "return redis.call('DEL',KEYS[1]) else return 0 end",
                1,
                lock,
                token,
            )

    async def execute(self, job_id: str):
        job = await self.store.get(job_id)
        if job is None:
            raise KeyError(job_id)
        await self.store.update(
            job_id, status="RUNNING", started_at=job.started_at or now(), attempts=job.attempts + 1
        )
        model = self.model_factory(self.agent_settings)
        saver = RedisCheckpointSaver(self.redis, self.store.prefix)
        graph = build_graph(
            model, self.agent_settings, saver, self.settings.reports_dir, self.retriever
        )
        config = {"configurable": {"thread_id": str(job.conversation_id)}, "recursion_limit": 32}
        snapshot = await graph.aget_state(config)
        if not snapshot.values or snapshot.values.get("job_id") != job_id:
            previous_context = (
                (
                    "Pregunta anterior: "
                    + snapshot.values.get("objective", "")[:1200]
                    + "\nRespuesta anterior: "
                    + snapshot.values.get("final_answer", "")[:2500]
                )
                if snapshot.values
                else ""
            )
            graph_input = {
                "messages": [
                    RemoveMessage(id=REMOVE_ALL_MESSAGES),
                    *snapshot.values.get("messages", [])[-4:],
                    HumanMessage(content=job.question),
                ],
                "objective": job.question,
                "next_agent": "researcher",
                "instruction": "",
                "decisions": Overwrite([]),
                "contributions": Overwrite([]),
                "delegations": 0,
                "validation_feedback": [],
                "approved": False,
                "status": "running",
                "final_answer": "",
                "job_id": job_id,
                "operation": job.operation,
                "human_decision": "pending",
                "report_path": "",
                "previous_context": previous_context,
            }
        elif job.approval and any(task.interrupts for task in snapshot.tasks):
            graph_input = Command(resume=job.approval.model_dump())
        else:
            graph_input = None  # Reanudar pasos pendientes, sin agregar de nuevo el prompt.
        attributes = {
            "openinference.span.kind": "CHAIN",
            "session.id": str(job.conversation_id),
            "input.value": json.dumps({"question": job.question, "operation": job.operation}),
            "input.mime_type": "application/json",
            "metadata": json.dumps(
                {"job_id": job_id, "batch_id": job.batch_id, "operation": job.operation}
            ),
        }
        name = "task.resume" if job.approval else "task.execute"
        with tracer().start_as_current_span(
            name, attributes=attributes, record_exception=False, set_status_on_exception=False
        ) as span:
            trace_id = format(span.get_span_context().trace_id, "032x")
            await self.store.update(job_id, trace_id=trace_id)
            try:
                if graph_input is None and snapshot.values and not snapshot.next:
                    result = snapshot.values
                else:
                    with tracing_context(enabled=False):
                        result = await graph.ainvoke(graph_input, config, durability="sync")
                snapshot = await graph.aget_state(config)
                interrupts = [item.value for task in snapshot.tasks for item in task.interrupts]
                usages = [
                    call["usage"] for call in getattr(model, "calls", []) if call.get("usage")
                ]
                usage = {
                    "input_tokens": sum(u["input_tokens"] for u in usages),
                    "output_tokens": sum(u["output_tokens"] for u in usages),
                }
                if interrupts:
                    await self.store.update(
                        job_id,
                        status="WAITING_APPROVAL",
                        interrupt=interrupts[0],
                        answer=result.get("final_answer"),
                        token_usage=usage,
                    )
                    span.set_attribute("output.value", "WAITING_APPROVAL")
                elif result.get("human_decision") == "rejected":
                    await self.store.update(
                        job_id,
                        status="REJECTED",
                        finished_at=now(),
                        answer=result["final_answer"],
                        interrupt=None,
                    )
                    span.set_attribute("output.value", "REJECTED")
                elif result.get("status") != "complete":
                    raise RuntimeError("El grafo terminó sin completar el análisis.")
                else:
                    changes = {
                        "status": "DONE",
                        "answer": result["final_answer"],
                        "finished_at": now(),
                        "report_path": result.get("report_path") or None,
                        "interrupt": None,
                    }
                    if usages:
                        changes["token_usage"] = usage
                    await self.store.update(job_id, **changes)
                    span.set_attribute("output.value", result["final_answer"])
            except Exception as error:
                span.set_status(Status(StatusCode.ERROR, type(error).__name__))
                raise
        await flush()

    async def consume(self):
        while True:
            try:
                claimed = await self.redis.xautoclaim(
                    self.store.stream,
                    self.store.group,
                    self.consumer,
                    self.settings.lease_seconds * 1000,
                    start_id="0-0",
                    count=1,
                )
                messages = claimed[1]
                if not messages:
                    batches = await self.redis.xreadgroup(
                        self.store.group,
                        self.consumer,
                        {self.store.stream: ">"},
                        count=1,
                        block=1000,
                    )
                    messages = batches[0][1] if batches else []
                for message_id, fields in messages:
                    await self.process_message(message_id, fields)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.error("worker retry: %s", type(error).__name__)
                await asyncio.sleep(1)


async def main():
    settings = load_settings()
    configure(settings)
    redis = Redis.from_url(
        settings.redis_url.get_secret_value(),
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=10,
    )
    store = JobStore(redis, settings)
    worker = Worker(store)
    await worker.prepare()
    try:
        await asyncio.gather(*(worker.consume() for _ in range(settings.worker_concurrency)))
    finally:
        await flush()
        await redis.aclose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
