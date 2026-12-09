"""Application container: wires configuration, database, services, providers and jobs."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

import httpx

from .config import Settings
from .db import Database
from .providers.base import HttpClient, Store
from .providers.finance import FinanceService
from .providers.news import NewsService
from .providers.sports import SportsService
from .providers.weather import WeatherService
from .scheduler import Scheduler
from .services.accounts import Accounts
from .services.catalog import AdService, AnnouncementService, ScoreService, SettingsStore, ShopService, seed
from .services.community import BoardService, MailService
from .services.security import RateLimiter

log = logging.getLogger(__name__)


class Hub:
    """Registry of live sessions: who's online, notifications, disconnects, game invites."""

    def __init__(self) -> None:
        self.sessions: dict[int, object] = {}
        self._next = 1

    def add(self, session) -> int:
        sid = self._next
        self._next += 1
        self.sessions[sid] = session
        return sid

    def remove(self, sid: int) -> None:
        self.sessions.pop(sid, None)

    def by_member(self, member_id: str) -> list:
        return [s for s in self.sessions.values() if getattr(s, "member", None) is not None
                and s.member.member_id == member_id]

    def notify_member(self, member_id: str, kind: str, payload: object = None) -> None:
        for s in self.by_member(member_id):
            s.notify(kind, payload)

    def broadcast(self, kind: str, payload: object = None) -> None:
        for s in list(self.sessions.values()):
            s.notify(kind, payload)


class App:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        try:
            self.tz = ZoneInfo(settings.timezone)
        except Exception:
            log.warning("unknown TIMEZONE %s, using UTC", settings.timezone)
            self.tz = ZoneInfo("UTC")
        self.db = Database(settings.db_url, settings.sync_db_url)
        self.http = HttpClient(settings.http_user_agent, settings.http_timeout, transport=transport)
        self.store = Store(self.db)
        self.accounts = Accounts(self.db, max_failures=settings.login_max_failures,
                                 lockout_minutes=settings.login_lockout_minutes)
        self.mail = MailService(self.db, mailbox_limit=settings.mailbox_limit, per_hour=settings.mail_send_per_hour)
        self.boards = BoardService(self.db, per_hour=settings.posts_per_hour)
        self.news = NewsService(self.db, self.http, self.store, retention_days=settings.news_retention_days,
                                refresh_interval=settings.news_refresh_interval)
        self.weather = WeatherService(self.http, self.store, provider=settings.weather_provider,
                                      units=settings.weather_units, refresh_interval=settings.weather_refresh_interval,
                                      nws_agent=settings.nws_agent)
        self.sports = SportsService(self.http, self.store, api_key=settings.thesportsdb_api_key.get_secret_value(),
                                    provider=settings.sports_provider, leagues=settings.league_list,
                                    refresh_interval=settings.sports_refresh_interval)
        self.finance = FinanceService(self.http, self.store, provider=settings.finance_provider,
                                      finnhub_key=settings.finnhub_api_key.get_secret_value(),
                                      alphavantage_key=settings.alphavantage_api_key.get_secret_value(),
                                      refresh_interval=settings.finance_refresh_interval)
        self.ads = AdService(self.db)
        self.announcements = AnnouncementService(self.db)
        self.shop = ShopService(self.db)
        self.scores = ScoreService(self.db)
        self.config = SettingsStore(self.db)
        self.hub = Hub()
        self.login_limiter = RateLimiter(12, 900)  # failed sign-ons per IP per 15 minutes
        self.register_limiter = RateLimiter(3, 3600)  # new memberships per IP per hour
        self.instance_id = settings.instance_id or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self.scheduler = Scheduler(self.db, self.instance_id)
        self.started_at = None

    # -- lifecycle --------------------------------------------------------------------------------
    async def startup(self, *, run_jobs: bool = True) -> None:
        await asyncio.to_thread(self.db.migrate)
        counts = await seed(self.db)
        n = await self.news.seed_sources(self.settings.news_feeds_file)
        await self.config.load()
        log.info("content ready", extra={**counts, "feeds": n})
        await self._ensure_sysop()
        if run_jobs:
            self._register_jobs()
            self.scheduler.start()

    async def shutdown(self) -> None:
        await self.scheduler.stop()
        await self.http.aclose()
        await self.db.dispose()

    async def _ensure_sysop(self) -> None:
        """First-run administrator setup: only from a secret file, never a built-in default."""
        s = self.settings
        existing = await self.accounts.get(s.admin_username)
        if existing is not None:
            from .services.catalog import seed_welcome

            await seed_welcome(self.db, existing)
            return
        if s.admin_initial_password_file and s.admin_initial_password_file.is_file():
            pw = s.admin_initial_password_file.read_text(encoding="utf-8").strip()
            m = await self.accounts.register("System Operator", pw, role="sysop", member_id=s.admin_username)
            # a password that sat in a file is treated as temporary: change it at first sign-on
            await self.accounts.update(m.id, actor="system", must_change_password=True)
            from .services.catalog import seed_welcome

            await seed_welcome(self.db, m)
            log.warning("sysop account created from ADMIN_INITIAL_PASSWORD_FILE; delete that file now",
                        extra={"member_id": m.member_id})
        else:
            log.warning("no sysop account yet: run `prodigy-revival create-sysop` inside the container",
                        extra={"member_id": s.admin_username})

    # -- background jobs -----------------------------------------------------------------------------
    def _register_jobs(self) -> None:
        s = self.settings
        self.scheduler.add("news", s.news_refresh_interval, self.news.refresh_all, initial_delay=2)
        self.scheduler.add("weather", s.weather_refresh_interval, self.refresh_weather, initial_delay=5)
        if self.sports.enabled:
            self.scheduler.add("sports", s.sports_refresh_interval, self.refresh_sports, initial_delay=8,
                               timeout=600)
        self.scheduler.add("finance", s.finance_refresh_interval, self.refresh_finance, initial_delay=10)
        self.scheduler.add("cleanup", 3600, self.cleanup, initial_delay=60)

    async def refresh_weather(self) -> None:
        from .db.models import utcnow

        queries = {self.settings.default_location}
        # keep recently viewed locations warm (members' saved places)
        for e in await self.store.keys_used_since("wx:", utcnow() - timedelta(hours=12)):
            loc = e.data.get("_loc") if isinstance(e.data, dict) else None
            if loc:
                queries.add(f"{loc['lat']},{loc['lon']}")
        for q in list(queries)[:25]:
            try:
                loc = await self.weather.resolve(q)
                await self.weather.report(loc, force=True)
            except Exception as e:
                log.warning("weather refresh failed", extra={"query": q, "error": str(e)[:120]})

    async def refresh_sports(self) -> None:
        for lg in self.sports.leagues:
            try:
                await self.sports.scoreboard(lg, force=True)
            except Exception as e:
                log.warning("sports refresh failed", extra={"league": lg, "error": str(e)[:120]})
            await asyncio.sleep(3)  # stay well inside the free tier's request rate

    async def refresh_finance(self) -> None:
        s = self.settings
        try:
            await self.finance.currencies(s.currency_base, s.currency_list, force=True)
        except Exception as e:
            log.warning("currency refresh failed", extra={"error": str(e)[:120]})
        if self.finance.quotes_configured:
            for sym in s.symbol_list[:20]:
                try:
                    await self.finance.quote(sym, force=True)
                except Exception as e:
                    log.warning("quote refresh failed", extra={"symbol": sym, "error": str(e)[:120]})
                await asyncio.sleep(1.5 if self.finance.provider == "finnhub" else 15)

    async def cleanup(self) -> None:
        purged = await self.store.purge(timedelta(days=3))
        news = await self.news.purge()
        log.info("cleanup", extra={"cache_purged": purged, "news_purged": news})
