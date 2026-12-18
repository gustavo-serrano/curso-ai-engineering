import asyncio
from uuid import uuid4

import fakeredis.aioredis
import httpx
from pydantic import SecretStr

from app.config import Settings
from app.main import create_app
from app.schemas import ApprovalRequest, TaskRequest
from app.store import JobConflict, JobStore


def settings(tmp_path):
    return Settings(
        api_key=SecretStr("test-client"),
        approval_key=SecretStr("test-approver"),
        observability_enabled=False,
        storage_dir=tmp_path / "storage",
        reports_dir=tmp_path / "reports",
        redis_prefix="test:" + uuid4().hex,
        knowledge_dir=tmp_path / "knowledge",
    )


def test_five_concurrent_requests_enqueue_without_running_graph(tmp_path):
    async def scenario():
        config = settings(tmp_path)
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        app = create_app(config, redis=redis)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                replies = await asyncio.gather(
                    *(
                        client.post(
                            "/tasks",
                            headers={"X-API-Key": "test-client"},
                            json={"question": "Comparar métodos de recuperación RAG"},
                        )
                        for _ in range(5)
                    )
                )
                assert all(response.status_code == 202 for response in replies)
                jobs = [response.json() for response in replies]
                assert len({job["job_id"] for job in jobs}) == 5
                assert all(job["status"] == "PENDING" for job in jobs)
                assert await redis.xlen(app.state.store.stream) == 5
                assert (await client.get("/health")).status_code == 200
        await redis.aclose()

    asyncio.run(scenario())


def test_credentials_uuid_and_approval_state_are_checked(tmp_path):
    async def scenario():
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        app = create_app(settings(tmp_path), redis=redis)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                assert (
                    await client.post("/tasks", json={"question": "Mi consulta RAG"})
                ).status_code == 401
                key = {"X-API-Key": "test-client"}
                assert (await client.get("/tasks/no-es-uuid", headers=key)).status_code == 422
                assert (await client.get(f"/tasks/{uuid4()}", headers=key)).status_code == 404
                reply = await client.post(
                    "/tasks",
                    headers=key,
                    json={"question": "Consulta RAG", "operation": "publish_report"},
                )
                job_id = reply.json()["job_id"]
                assert (
                    await client.post(
                        f"/tasks/{job_id}/approve",
                        headers=key,
                        json={"approved": True, "approver": "docente"},
                    )
                ).status_code == 401
                admin = {"X-Approval-Key": "test-approver"}
                assert (
                    await client.post(
                        f"/tasks/{job_id}/approve",
                        headers=admin,
                        json={"approved": True, "approver": "docente"},
                    )
                ).status_code == 409
                await app.state.store.update(job_id, status="WAITING_APPROVAL")
                assert (
                    await client.post(
                        f"/tasks/{job_id}/approve",
                        headers=admin,
                        json={"approved": True, "approver": "docente"},
                    )
                ).status_code == 202
                assert (
                    await client.post(
                        f"/tasks/{job_id}/approve",
                        headers=admin,
                        json={"approved": True, "approver": "docente"},
                    )
                ).status_code == 409
        await redis.aclose()

    asyncio.run(scenario())


def test_approval_is_atomic_and_not_duplicated(tmp_path):
    async def scenario():
        redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        store = JobStore(redis, settings(tmp_path))
        await store.setup()
        job = await store.create(TaskRequest(question="Consulta sobre RAG"))
        await store.update(str(job.job_id), status="WAITING_APPROVAL")
        decision = ApprovalRequest(approved=True, approver="docente")
        results = await asyncio.gather(
            *(store.approve(str(job.job_id), decision) for _ in range(2)), return_exceptions=True
        )
        assert sum(isinstance(result, JobConflict) for result in results) == 1
        assert await redis.xlen(store.stream) == 2  # solicitud inicial + una reanudación
        await redis.aclose()

    asyncio.run(scenario())
