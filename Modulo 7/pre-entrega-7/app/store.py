"""Trabajos y cola Redis Streams; cambios de estado y reencolado son atómicos."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import ResponseError, WatchError

from app.config import Settings
from app.schemas import ApprovalRequest, Job, TaskRequest


class JobConflict(ValueError):
    pass


class JobStore:
    def __init__(self, redis: Redis, settings: Settings):
        self.redis = redis
        self.settings = settings
        self.prefix = settings.redis_prefix
        self.stream = self.prefix + ":queue"
        self.group = "workers"

    def key(self, job_id: str) -> str:
        return self.prefix + ":job:" + job_id

    async def setup(self) -> None:
        try:
            await self.redis.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise

    async def create(self, request: TaskRequest) -> Job:
        job = Job(job_id=uuid4(), **request.model_dump())
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.set(self.key(str(job.job_id)), job.model_dump_json())
            pipe.xadd(self.stream, {"job_id": str(job.job_id)})
            await pipe.execute()
        return job

    async def get(self, job_id: str) -> Job | None:
        raw = await self.redis.get(self.key(job_id))
        return Job.model_validate_json(raw) if raw else None

    async def update(self, job_id: str, **changes) -> Job:
        for _ in range(5):
            async with self.redis.pipeline(transaction=True) as pipe:
                try:
                    await pipe.watch(self.key(job_id))
                    raw = await pipe.get(self.key(job_id))
                    if raw is None:
                        raise KeyError(job_id)
                    job = Job.model_validate_json(raw)
                    updated = Job.model_validate({**job.model_dump(), **changes})
                    pipe.multi()
                    pipe.set(self.key(job_id), updated.model_dump_json())
                    await pipe.execute()
                    return updated
                except WatchError:
                    continue
        raise JobConflict("El trabajo fue modificado simultáneamente.")

    async def approve(self, job_id: str, request: ApprovalRequest) -> Job:
        async with self.redis.pipeline(transaction=True) as pipe:
            try:
                await pipe.watch(self.key(job_id))
                raw = await pipe.get(self.key(job_id))
                if raw is None:
                    raise KeyError(job_id)
                job = Job.model_validate_json(raw)
                if job.status != "WAITING_APPROVAL":
                    raise JobConflict("El trabajo no está esperando aprobación.")
                changes = {"approval": request.model_dump(), "status": "PENDING"}
                updated = Job.model_validate({**job.model_dump(), **changes})
                pipe.multi()
                pipe.set(self.key(job_id), updated.model_dump_json())
                pipe.xadd(self.stream, {"job_id": job_id})
                await pipe.execute()
                return updated
            except WatchError:
                raise JobConflict("La aprobación ya fue procesada o el trabajo cambió.") from None


def now() -> str:
    return datetime.now(UTC).isoformat()
