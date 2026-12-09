"""Live news aggregation from RSS/Atom feeds.

Only the headline and the provider-supplied summary are stored and shown (trimmed), together
with the source name and the original URL. Full articles are never fetched or reproduced.
"""

from __future__ import annotations

import asyncio
import calendar
import hashlib
import html
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import feedparser
import yaml
from sqlalchemy import delete, func, select

from ..db import Database
from ..db.models import FeedSource, NewsItem, utcnow
from .base import HttpClient, Store

log = logging.getLogger(__name__)

CATEGORIES = ["national", "world", "business", "technology", "science", "entertainment", "sports", "local"]
CATEGORY_TITLES = {
    "national": "NATIONAL NEWS", "world": "WORLD NEWS", "business": "BUSINESS NEWS",
    "technology": "TECHNOLOGY", "science": "SCIENCE", "entertainment": "ENTERTAINMENT",
    "sports": "SPORTS NEWS", "local": "LOCAL NEWS",
}
SUMMARY_LIMIT = 700
DEFAULT_FEEDS = Path(__file__).resolve().parent.parent / "content" / "feeds.yaml"

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def clean_html(text: str, limit: int = SUMMARY_LIMIT) -> str:
    text = _TAG.sub(" ", text or "")
    text = html.unescape(text)
    text = "".join(ch for ch in text if ch.isprintable() or ch in " \n")
    text = _WS.sub(" ", text).strip()
    if len(text) > limit:
        text = text[: limit - 3].rsplit(" ", 1)[0] + "..."
    return text


def item_uid(link: str, title: str) -> str:
    base = (link or "").split("?")[0].split("#")[0].lower().rstrip("/") or title.lower().strip()
    return hashlib.sha256(base.encode()).hexdigest()[:40]


def title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", title.lower())[:80]


@dataclass
class ParsedItem:
    uid: str
    title: str
    summary: str
    url: str
    published_at: datetime


def parse_feed(content: bytes) -> list[ParsedItem]:
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"unparseable feed: {parsed.get('bozo_exception')}")
    now = utcnow()
    items: list[ParsedItem] = []
    for e in parsed.entries[:60]:
        title = clean_html(e.get("title", ""), 300)
        if not title:
            continue
        link = e.get("link", "") or ""
        if not link.startswith(("http://", "https://")):
            link = ""
        summary = clean_html(e.get("summary", "") or e.get("description", ""))
        if summary.lower().startswith(title.lower()) and len(summary) <= len(title) + 3:
            summary = ""
        t = e.get("published_parsed") or e.get("updated_parsed")
        published = datetime.fromtimestamp(calendar.timegm(t), UTC).replace(tzinfo=None) if t else now
        if published > now + timedelta(hours=1):
            published = now
        items.append(ParsedItem(item_uid(link, title), title, summary, link[:600], published))
    return items


class NewsService:
    def __init__(self, db: Database, http: HttpClient, store: Store, *, retention_days: int = 7,
                 refresh_interval: int = 1200) -> None:
        self.db = db
        self.http = http
        self.store = store
        self.retention = timedelta(days=retention_days)
        self.refresh_interval = refresh_interval
        # feeds download concurrently, but de-duplication + insert must be serial, or two sources
        # carrying the same story could both insert it before either commits
        self._insert_lock = asyncio.Lock()

    async def seed_sources(self, path: Path | None = None) -> int:
        """Load the feed list into the database if no sources exist yet."""
        async with self.db.tx() as s:
            n = (await s.execute(select(func.count(FeedSource.id)))).scalar_one()
            if n:
                return 0
            data = yaml.safe_load((path or DEFAULT_FEEDS).read_text())
            count = 0
            for f in data.get("feeds", []):
                if f.get("category") not in CATEGORIES:
                    continue
                s.add(FeedSource(name=str(f["name"])[:60], url=str(f["url"])[:400], category=f["category"]))
                count += 1
            return count

    async def sources(self) -> list[FeedSource]:
        async with self.db.session() as s:
            return list((await s.execute(select(FeedSource).order_by(FeedSource.category, FeedSource.name))).scalars())

    async def refresh_all(self) -> dict[str, int]:
        sources = [x for x in await self.sources() if x.enabled]
        results = await asyncio.gather(*(self.refresh_source(x.id) for x in sources), return_exceptions=True)
        await self.purge()
        out = {}
        for src, r in zip(sources, results, strict=True):
            out[src.name] = r if isinstance(r, int) else -1
        ok = any(v >= 0 for v in out.values()) or not out
        await self.store.record("news", ok, "" if ok else "all feeds failed")
        return out

    async def refresh_source(self, source_id: int) -> int:
        async with self.db.session() as s:
            src = await s.get(FeedSource, source_id)
            if src is None:
                return 0
            url, name, category = src.url, src.name, src.category
        try:
            resp = await self.http.get(url, headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"})
            items = await asyncio.to_thread(parse_feed, resp.content)
        except Exception as e:
            msg = f"{e.__class__.__name__}: {e}"[:200]
            async with self.db.tx() as s:
                src = await s.get(FeedSource, source_id)
                if src:
                    src.last_attempt_at, src.last_error = utcnow(), msg
                    src.fail_count += 1
            log.warning("feed refresh failed", extra={"feed": name, "error": msg})
            raise
        new = 0
        async with self._insert_lock, self.db.tx() as s:
            existing = set((await s.execute(select(NewsItem.uid).where(NewsItem.uid.in_([i.uid for i in items])))).scalars())
            # cross-source de-duplication on near-identical headlines within the category
            recent_titles = {title_key(t) for t in (await s.execute(
                select(NewsItem.title).where(NewsItem.category == category,
                                             NewsItem.published_at >= utcnow() - timedelta(days=2)))).scalars()}
            for i in items:
                if i.uid in existing or title_key(i.title) in recent_titles:
                    continue
                s.add(NewsItem(uid=i.uid, source_id=source_id, source=name, category=category, title=i.title,
                               summary=i.summary, url=i.url, published_at=i.published_at))
                recent_titles.add(title_key(i.title))
                existing.add(i.uid)
                new += 1
            src = await s.get(FeedSource, source_id)
            if src:
                src.last_attempt_at = src.last_ok_at = utcnow()
                src.last_error = ""
                src.fail_count = 0
                src.item_count = len(items)
        return new

    async def purge(self) -> int:
        async with self.db.tx() as s:
            r = await s.execute(delete(NewsItem).where(NewsItem.published_at < utcnow() - self.retention))
            return r.rowcount or 0

    async def headlines(self, category: str | None = None, limit: int = 60) -> list[NewsItem]:
        async with self.db.session() as s:
            q = select(NewsItem)
            if category:
                q = q.where(NewsItem.category == category)
            q = q.order_by(NewsItem.published_at.desc()).limit(limit)
            return list((await s.execute(q)).scalars())

    async def top_mixed(self, limit: int = 5) -> list[NewsItem]:
        """Front-page mix: newest national/world first, then other categories."""
        out: list[NewsItem] = []
        for cat in ("national", "world", "business", "technology", "science"):
            out.extend((await self.headlines(cat, 2))[:2 if cat in ("national", "world") else 1])
        out.sort(key=lambda n: n.published_at, reverse=True)
        return out[:limit]

    async def item(self, item_id: int) -> NewsItem | None:
        async with self.db.session() as s:
            return await s.get(NewsItem, item_id)

    async def category_status(self, category: str) -> tuple[datetime | None, bool, int]:
        """(last successful refresh, stale?, enabled sources) for a category."""
        async with self.db.session() as s:
            srcs = list((await s.execute(select(FeedSource).where(FeedSource.category == category,
                                                                  FeedSource.enabled.is_(True)))).scalars())
        oks = [x.last_ok_at for x in srcs if x.last_ok_at]
        last = max(oks) if oks else None
        # with no sources at all there is nothing to be out of date; the screen says so instead
        stale = bool(srcs) and (last is None or (utcnow() - last) > timedelta(seconds=self.refresh_interval * 3))
        return last, stale, len(srcs)

    async def add_source(self, name: str, url: str, category: str) -> FeedSource:
        if category not in CATEGORIES:
            raise ValueError("unknown category")
        if not url.startswith(("http://", "https://")):
            raise ValueError("feed URL must start with http:// or https://")
        async with self.db.tx() as s:
            f = FeedSource(name=name[:60], url=url[:400], category=category)
            s.add(f)
            await s.flush()
            return f

    async def set_enabled(self, source_id: int, enabled: bool) -> None:
        async with self.db.tx() as s:
            f = await s.get(FeedSource, source_id)
            if f:
                f.enabled = enabled

    async def remove_source(self, source_id: int) -> None:
        async with self.db.tx() as s:
            await s.execute(delete(FeedSource).where(FeedSource.id == source_id))
