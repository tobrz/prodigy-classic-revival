"""Shared plumbing for external data providers: HTTP, caching and health tracking.

Rules every provider follows:
* never fabricate data - on failure, serve the last cached copy marked stale, or a clear notice
* bounded timeouts, limited retries with backoff, and a minimum interval per host
* a provider failure is recorded in ``provider_health`` and never propagates to a session
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, select

from ..db import Database
from ..db.models import CacheEntry, ProviderHealth, utcnow

log = logging.getLogger(__name__)


class ProviderError(Exception):
    pass


class NotConfigured(ProviderError):
    pass


class HttpClient:
    """One pooled client for all providers, with polite per-host pacing."""

    def __init__(self, user_agent: str, timeout: float = 12.0, min_interval: float = 1.0,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = httpx.AsyncClient(
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
            timeout=httpx.Timeout(timeout, connect=min(timeout, 6.0)),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=12, max_keepalive_connections=6),
            transport=transport,
        )
        self.min_interval = min_interval
        self.backoff = 1.0  # seconds; multiplied by 2**attempt between retries
        # hosts with strict free-tier rate limits get extra spacing between requests
        self.host_interval = {"www.thesportsdb.com": 2.5, "www.alphavantage.co": 13.0}
        self._host_next: dict[str, float] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._global = asyncio.Semaphore(6)

    async def get(self, url: str, *, params: dict | None = None, headers: dict | None = None,
                  retries: int = 2, max_bytes: int = 4_000_000) -> httpx.Response:
        host = urlsplit(url).netloc
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            async with lock:  # serialise per host so we honour min_interval
                wait = self._host_next.get(host, 0) - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                self._host_next[host] = time.monotonic() + self.host_interval.get(host, self.min_interval)
            try:
                async with self._global:
                    resp = await self._client.get(url, params=params, headers=headers)
                if len(resp.content) > max_bytes:
                    raise ProviderError(f"response too large from {host}")
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise ProviderError(f"HTTP {resp.status_code} from {host}")
                if resp.status_code >= 400:
                    # client errors will not improve with retries
                    raise ProviderError(f"HTTP {resp.status_code} from {host}")
                return resp
            except (httpx.HTTPError, ProviderError) as e:
                last_exc = e
                if isinstance(e, ProviderError) and "HTTP 4" in str(e) and "429" not in str(e):
                    break
                if attempt < retries:
                    await asyncio.sleep(min(8.0, self.backoff * ((2**attempt) + random.random())))
        raise ProviderError(str(last_exc) or last_exc.__class__.__name__) from last_exc

    async def aclose(self) -> None:
        await self._client.aclose()


@dataclass
class Cached:
    data: Any
    fetched_at: datetime
    stale: bool
    error: str = ""


class Store:
    """Cache + health persistence (in the database, so it survives restarts)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, key: str) -> CacheEntry | None:
        async with self.db.session() as s:
            return await s.get(CacheEntry, key)

    async def put(self, key: str, provider: str, data: Any, ttl: int) -> None:
        now = utcnow()
        async with self.db.tx() as s:
            e = await s.get(CacheEntry, key)
            if e is None:
                e = CacheEntry(key=key, provider=provider, data=data, fetched_at=now,
                               expires_at=now + timedelta(seconds=ttl), last_used_at=now)
                s.add(e)
            else:
                e.data, e.fetched_at, e.expires_at, e.provider = data, now, now + timedelta(seconds=ttl), provider

    async def touch(self, key: str) -> None:
        async with self.db.tx() as s:
            e = await s.get(CacheEntry, key)
            if e is not None:
                e.last_used_at = utcnow()

    async def keys_used_since(self, prefix: str, since: datetime) -> list[CacheEntry]:
        async with self.db.session() as s:
            q = select(CacheEntry).where(CacheEntry.key.startswith(prefix), CacheEntry.last_used_at >= since)
            return list((await s.execute(q)).scalars())

    async def purge(self, older_than: timedelta) -> int:
        cutoff = utcnow() - older_than
        async with self.db.tx() as s:
            r = await s.execute(delete(CacheEntry).where(CacheEntry.expires_at < cutoff))
            return r.rowcount or 0

    async def record(self, name: str, ok: bool, error: str = "") -> None:
        async with self.db.tx() as s:
            h = await s.get(ProviderHealth, name)
            if h is None:
                h = ProviderHealth(name=name, consecutive_failures=0, last_error="")
                s.add(h)
            h.last_attempt_at = utcnow()
            if ok:
                h.last_ok_at = h.last_attempt_at
                h.consecutive_failures = 0
                h.last_error = ""
            else:
                h.consecutive_failures = (h.consecutive_failures or 0) + 1
                h.last_error = error[:200]

    async def health(self) -> list[ProviderHealth]:
        async with self.db.session() as s:
            return list((await s.execute(select(ProviderHealth).order_by(ProviderHealth.name))).scalars())

    async def cached_fetch(self, key: str, provider: str, ttl: int, fetch, *, force: bool = False) -> Cached:
        """Return fresh cache, or fetch; on failure fall back to the last good copy (marked stale)."""
        entry = await self.get(key)
        now = utcnow()
        if entry is not None and not force and entry.expires_at > now:
            return Cached(entry.data, entry.fetched_at, stale=False)
        try:
            data = await fetch()
        except NotConfigured:
            raise
        except Exception as e:
            msg = f"{e.__class__.__name__}: {e}"[:200]
            log.warning("provider fetch failed", extra={"provider": provider, "key": key, "error": msg})
            await self.record(provider, False, msg)
            if entry is not None:
                return Cached(entry.data, entry.fetched_at, stale=True, error=msg)
            raise ProviderError(msg) from e
        await self.put(key, provider, data, ttl)
        await self.record(provider, True)
        return Cached(data, utcnow(), stale=False)
