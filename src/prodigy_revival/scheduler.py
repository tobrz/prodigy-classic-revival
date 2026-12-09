"""Background jobs: data refreshes, cache cleanup and retention.

Jobs run as asyncio tasks in the server process. All their I/O is asynchronous and CPU-heavy
parsing goes to worker threads, so they never block interactive sessions. When several
instances share one database, a lease row in ``scheduler_locks`` elects a single leader so
scheduled jobs are not duplicated.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select

from .db import Database
from .db.models import SchedulerLock, utcnow

log = logging.getLogger(__name__)
LEASE = timedelta(seconds=90)


@dataclass
class Job:
    name: str
    interval: float
    func: Callable[[], Awaitable[object]]
    timeout: float = 300
    initial_delay: float = 0
    next_run: float = 0
    last_ok: float | None = None
    last_error: str = ""
    running: bool = False
    runs: int = 0
    failures: int = 0
    trigger: asyncio.Event = field(default_factory=asyncio.Event)


class Scheduler:
    def __init__(self, db: Database, instance_id: str) -> None:
        self.db = db
        self.instance_id = instance_id
        self.jobs: dict[str, Job] = {}
        self.is_leader = False
        self._task: asyncio.Task | None = None
        self._running: set[asyncio.Task] = set()
        self._wake = asyncio.Event()

    def add(self, name: str, interval: float, func: Callable[[], Awaitable[object]], *, timeout: float = 300,
            initial_delay: float = 0) -> None:
        self.jobs[name] = Job(name, max(30.0, interval), func, timeout, initial_delay)

    def trigger(self, name: str) -> bool:
        """Run a job as soon as possible (SysOp 'refresh now')."""
        job = self.jobs.get(name)
        if job is None:
            return False
        job.next_run = 0
        self._wake.set()
        return True

    async def _acquire_lease(self) -> bool:
        now = utcnow()
        try:
            async with self.db.tx() as s:
                lock = await s.get(SchedulerLock, "leader")
                if lock is None:
                    s.add(SchedulerLock(name="leader", owner=self.instance_id, expires_at=now + LEASE))
                    return True
                if lock.owner == self.instance_id or lock.expires_at < now:
                    lock.owner = self.instance_id
                    lock.expires_at = now + LEASE
                    return True
                return False
        except Exception:
            log.exception("scheduler lease check failed")
            return False

    async def leader(self) -> str:
        async with self.db.session() as s:
            lock = (await s.execute(select(SchedulerLock).where(SchedulerLock.name == "leader"))).scalar_one_or_none()
            return lock.owner if lock else ""

    def start(self) -> None:
        start = time.monotonic()
        for j in self.jobs.values():
            j.next_run = start + j.initial_delay
        self._task = asyncio.create_task(self._loop(), name="scheduler")

    async def _loop(self) -> None:
        last_lease = 0.0
        while True:
            now = time.monotonic()
            if now - last_lease > 30:
                was = self.is_leader
                self.is_leader = await self._acquire_lease()
                last_lease = now
                if self.is_leader != was:
                    log.info("scheduler leadership changed", extra={"leader": self.is_leader})
            if self.is_leader:
                for job in self.jobs.values():
                    if not job.running and job.next_run <= now:
                        job.running = True
                        t = asyncio.create_task(self._run(job), name=f"job:{job.name}")
                        self._running.add(t)
                        t.add_done_callback(self._running.discard)
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=5)

    async def _run(self, job: Job) -> None:
        started = time.monotonic()
        try:
            await asyncio.wait_for(job.func(), timeout=job.timeout)
            job.last_ok = time.time()
            job.last_error = ""
            log.info("job finished", extra={"job": job.name, "seconds": round(time.monotonic() - started, 2)})
        except Exception as e:
            job.failures += 1
            job.last_error = f"{e.__class__.__name__}: {e}"[:200]
            log.warning("job failed", extra={"job": job.name, "error": job.last_error})
        finally:
            job.runs += 1
            job.running = False
            job.next_run = time.monotonic() + job.interval

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        for t in list(self._running):
            t.cancel()
        if self._running:
            await asyncio.gather(*self._running, return_exceptions=True)
        if self.is_leader:
            with contextlib.suppress(Exception):
                async with self.db.tx() as s:
                    lock = await s.get(SchedulerLock, "leader")
                    if lock and lock.owner == self.instance_id:
                        await s.delete(lock)
