"""The graphical browser client: an HTTP/JSON front door to the same services the Telnet and SSH
terminals use. No business logic lives here; every handler calls the shared services in
``services/`` and ``providers/`` and reads and writes the same database.

Security model
- Sessions: a random 256-bit token in an HttpOnly, SameSite=Strict cookie (Secure when
  WEB_COOKIE_SECURE=true). Only its SHA-256 hash is stored in the database.
- CSRF: every state-changing request must carry the per-session token in X-CSRF-Token. Requests
  made before sign-on must carry X-Requested-With (which forces a CORS preflight that this server
  never approves) and, when the browser sends one, an Origin matching the Host.
- XSS: the client never inserts HTML from data (DOM text nodes only), and a strict
  Content-Security-Policy forbids inline script, inline style and third-party origins.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import secrets
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from aiohttp import web
from sqlalchemy import delete, select

from .. import __version__
from ..db.models import Member, WebSession, utcnow
from ..providers.base import NotConfigured, ProviderError
from ..providers.finance import INDEX_PROXIES, future_value, loan_payment
from ..providers.news import CATEGORIES, CATEGORY_TITLES
from ..providers.sports import LEAGUES
from ..services.accounts import GUEST_ID, audit, normalize_id
from ..services.catalog import ShopService
from ..services.community import CommunityError
from ..ui.screens.common import historical_items, member_location
from ..ui.screens.finance import highlight_line
from ..ui.screens.games import GAMES
from ..ui.screens.sports import latest_final
from .games import GAME_NAMES, GameError, GameTable, Result, new_game

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
COOKIE = "prc_session"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


class Ctx:
    """Duck-types the bits of a terminal Session that the shared screen helpers read."""

    def __init__(self, app, member: Member | None, guest: bool) -> None:
        self.app = app
        self.member = member
        self._guest = guest

    @property
    def is_guest(self) -> bool:
        return self._guest

    @property
    def mode(self) -> str:
        m = self.member
        if m is not None and m.info_mode in ("live", "historical"):
            return m.info_mode
        return self.app.config.get("default_mode") or self.app.settings.default_mode

    def now(self) -> datetime:
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo(self.app.settings.timezone))
        if self.mode == "historical":
            with contextlib.suppress(ValueError):
                now = now.replace(year=self.app.settings.historical_year)
        return now


def guest_member() -> Member:
    from ..ui.screens.login import guest_member as gm

    return gm()


def member_json(m: Member, guest: bool = False) -> dict[str, Any]:
    return {"member_id": m.member_id, "display_name": m.display_name, "role": m.role, "guest": guest,
            "location": m.location_name or m.location_query or "", "info_mode": m.info_mode or "",
            "must_change_password": bool(m.must_change_password) and not guest,
            "since": iso(m.created_at), "watchlist": list(m.watchlist or []),
            "saved_locations": list(m.saved_locations or []), "chips": m.blackjack_chips}


class WebServer:
    def __init__(self, app) -> None:
        self.app = app
        self.st = app.settings
        self.games = GameTable()
        self.runner: web.AppRunner | None = None
        self._gc_task: asyncio.Task | None = None

    # -- plumbing ---------------------------------------------------------------------------------
    def build(self) -> web.Application:
        wa = web.Application(client_max_size=64 * 1024, middlewares=[self.headers_mw, self.auth_mw])
        r = wa.router
        r.add_get("/", self.index)
        r.add_get("/healthz", self.healthz)
        r.add_static("/static/", STATIC, show_index=False, append_version=False)
        g, p = r.add_get, r.add_post
        g("/api/config", self.config)
        p("/api/login", self.login)
        p("/api/guest", self.guest)
        p("/api/register", self.register)
        p("/api/logout", self.logout)
        g("/api/me", self.me)
        p("/api/password", self.password)
        p("/api/account", self.account_update)
        g("/api/account", self.account)
        g("/api/highlights", self.highlights)
        g("/api/ad", self.ad)
        g("/api/ads/{id}", self.ad_page)
        g("/api/news", self.news_menu)
        g("/api/news/{cat}", self.news_list)
        g("/api/article/{id}", self.article)
        g("/api/retro/{id}", self.retro)
        g("/api/weather", self.weather)
        p("/api/weather/location", self.weather_location)
        g("/api/sports", self.sports_menu)
        g("/api/sports/{league}", self.scoreboard)
        g("/api/standings/{league}", self.standings)
        g("/api/markets", self.markets)
        g("/api/quote/{symbol}", self.quote)
        p("/api/watchlist", self.watchlist)
        g("/api/convert", self.convert)
        g("/api/calc", self.calc)
        g("/api/mail/folder/{folder}", self.mail_folder)
        g("/api/mail/msg/{id}", self.mail_read)
        p("/api/mail/send", self.mail_send)
        p("/api/mail/draft", self.mail_draft)
        p("/api/mail/delete", self.mail_delete)
        g("/api/directory", self.directory)
        g("/api/members/{mid}", self.profile)
        g("/api/boards", self.boards)
        g("/api/boards/{id}", self.board_topics)
        p("/api/boards/{id}/topics", self.new_topic)
        g("/api/topics/{id}", self.topic)
        p("/api/topics/{id}/reply", self.reply)
        p("/api/topics/{id}/flags", self.topic_flags)
        p("/api/topics/{id}/delete", self.topic_delete)
        p("/api/posts/{id}/moderate", self.post_moderate)
        g("/api/shop", self.shop)
        g("/api/shop/{dept}", self.department)
        g("/api/cart", self.cart)
        p("/api/cart/add", self.cart_add)
        p("/api/cart/remove", self.cart_remove)
        p("/api/checkout", self.checkout)
        g("/api/orders", self.orders)
        g("/api/games", self.games_menu)
        g("/api/scores/{game}", self.scores)
        p("/api/games/{game}/start", self.game_start)
        p("/api/games/{game}/act", self.game_act)
        g("/api/announcements", self.announcements)
        g("/api/stats", self.stats)
        g("/api/admin/members", self.admin_members)
        p("/api/admin/members/{mid}", self.admin_member_action)
        g("/api/admin/audit", self.admin_audit)
        g("/api/admin/health", self.admin_health)
        p("/api/admin/announcements", self.admin_announce)
        return wa

    async def start(self) -> None:
        self.runner = web.AppRunner(self.build(), access_log=None, handle_signals=False)
        await self.runner.setup()
        site = web.TCPSite(self.runner, self.st.bind_host, self.st.web_port, shutdown_timeout=5)
        await site.start()
        self._gc_task = asyncio.create_task(self._gc())
        log.info("web listening", extra={"port": self.st.web_port})

    async def stop(self) -> None:
        if self._gc_task:
            self._gc_task.cancel()
        if self.runner:
            await self.runner.cleanup()

    async def _gc(self) -> None:
        while True:
            await asyncio.sleep(600)
            with contextlib.suppress(Exception):
                async with self.app.db.tx() as s:
                    await s.execute(delete(WebSession).where(WebSession.expires_at < utcnow()))

    def ip(self, request: web.Request) -> str:
        if self.st.web_trust_proxy:
            xff = request.headers.get("X-Forwarded-For", "")
            if xff:
                return xff.split(",")[0].strip()[:64]
        return (request.remote or "")[:64]

    @web.middleware
    async def headers_mw(self, request: web.Request, handler):
        try:
            resp = await handler(request)
        except web.HTTPException as e:
            resp = e
        except (CommunityError, GameError, ValueError) as e:
            resp = web.json_response({"error": str(e)}, status=400)
        except NotConfigured as e:
            resp = web.json_response({"error": str(e), "not_configured": True}, status=200)
        except ProviderError as e:
            resp = web.json_response({"error": str(e), "unavailable": True}, status=200)
        except Exception:
            log.exception("web handler failed", extra={"path": request.path})
            resp = web.json_response({"error": "Something went wrong. Please try again."}, status=500)
        h = resp.headers
        h["Content-Security-Policy"] = CSP
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        if request.path.startswith("/api/") or request.path == "/":
            h["Cache-Control"] = "no-store"
        elif request.path.startswith("/static/"):
            h["Cache-Control"] = "public, max-age=3600"
        if self.st.web_cookie_secure:
            h["Strict-Transport-Security"] = "max-age=31536000"
        return resp

    @web.middleware
    async def auth_mw(self, request: web.Request, handler):
        request["sess"] = None
        request["member"] = None
        request["guest"] = False
        if not request.path.startswith("/api/"):
            return await handler(request)
        token = request.cookies.get(COOKIE, "")
        if token:
            await self._load_session(request, token)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            self._check_csrf(request)
        return await handler(request)

    async def _load_session(self, request: web.Request, token: str) -> None:
        now = utcnow()
        async with self.app.db.tx() as s:
            ws = await s.get(WebSession, _hash(token))
            if ws is None or ws.expires_at < now or ws.last_seen < now - timedelta(minutes=self.st.web_idle_minutes):
                if ws is not None:
                    await s.delete(ws)
                return
            member = None
            if ws.member_pk:
                member = await s.get(Member, ws.member_pk)
                if member is None or member.status != "active":
                    await s.delete(ws)
                    return
            if (now - ws.last_seen).total_seconds() > 60:
                ws.last_seen = now
            s.expunge_all()
        request["sess"] = ws
        request["guest"] = ws.member_pk is None
        request["member"] = member if member is not None else guest_member()

    def _check_csrf(self, request: web.Request) -> None:
        origin = request.headers.get("Origin")
        if origin:
            host = request.headers.get("X-Forwarded-Host") if self.st.web_trust_proxy else None
            host = host or request.host
            if origin.split("://", 1)[-1] != host:
                raise web.HTTPForbidden(text="cross-origin request refused")
        ws = request["sess"]
        if ws is not None:
            if not secrets.compare_digest(request.headers.get("X-CSRF-Token", ""), ws.csrf):
                raise web.HTTPForbidden(text="missing or invalid CSRF token")
        elif request.headers.get("X-Requested-With") != "prodigy":
            raise web.HTTPForbidden(text="missing request header")

    async def _new_session(self, request: web.Request, member: Member | None, resp_body: dict[str, Any]) -> web.Response:
        old = request.cookies.get(COOKIE)
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        now = utcnow()
        async with self.app.db.tx() as s:
            if old:  # session fixation: never reuse a pre-login token
                await s.execute(delete(WebSession).where(WebSession.id == _hash(old)))
            s.add(WebSession(id=_hash(token), member_pk=member.id if member else None, csrf=csrf, created_at=now,
                             last_seen=now, expires_at=now + timedelta(hours=self.st.web_session_hours),
                             ip=self.ip(request), user_agent=request.headers.get("User-Agent", "")[:200]))
        resp = web.json_response({**resp_body, "csrf": csrf})
        resp.set_cookie(COOKIE, token, httponly=True, samesite="Strict", secure=self.st.web_cookie_secure,
                        path="/", max_age=self.st.web_session_hours * 3600)
        return resp

    async def body(self, request: web.Request) -> dict[str, Any]:
        try:
            data = await request.json()
        except Exception:
            raise web.HTTPBadRequest(text="expected a JSON body") from None
        if not isinstance(data, dict):
            raise web.HTTPBadRequest(text="expected a JSON object")
        return data

    def need(self, request: web.Request, *, member: bool = True) -> Member:
        m = request["member"]
        if m is None:
            raise web.HTTPUnauthorized(text="please sign on")
        if member and request["guest"]:
            raise web.HTTPForbidden(text="This is for members only. Sign on with a member ID (or join) to use it.")
        if m.must_change_password and member and request.path not in ("/api/password", "/api/me", "/api/logout"):
            raise web.HTTPForbidden(text="Please change your temporary password first.")
        return m

    def need_role(self, request: web.Request, *roles: str) -> Member:
        m = self.need(request)
        if m.role not in roles:
            raise web.HTTPForbidden(text="Not permitted.")
        return m

    def ctx(self, request: web.Request) -> Ctx:
        return Ctx(self.app, request["member"], request["guest"])

    @staticmethod
    def int_param(request: web.Request, name: str) -> int:
        try:
            return int(request.match_info[name])
        except (KeyError, ValueError):
            raise web.HTTPNotFound() from None

    # -- pages ------------------------------------------------------------------------------------
    async def index(self, request: web.Request) -> web.StreamResponse:
        return web.FileResponse(STATIC / "index.html")

    async def healthz(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "version": __version__})

    async def config(self, request: web.Request) -> web.Response:
        from ..ui.screens.login import guest_enabled

        st = self.st
        return web.json_response({
            "service_name": st.service_name, "description": st.service_description, "version": __version__,
            "guest": guest_enabled(self.ctx(request)), "registration": st.enable_registration,
            "telnet_port": st.telnet_port if st.enable_telnet else None, "ssh_port": st.ssh_port if st.enable_ssh else None,
            "motd": self.app.config.get("motd", "")})

    # -- sign-on ----------------------------------------------------------------------------------
    async def login(self, request: web.Request) -> web.Response:
        data = await self.body(request)
        ip = self.ip(request)
        if self.app.login_limiter.count(ip) >= self.app.login_limiter.limit:
            raise web.HTTPTooManyRequests(text="Too many failed sign-ons from your address. Try again later.")
        mid = normalize_id(str(data.get("member_id", "")))[:12]
        pw = str(data.get("password", ""))[:200]
        res = await self.app.accounts.authenticate(mid, pw, ip=ip, protocol="web")
        if res.member is None:
            self.app.login_limiter.allow(ip)
            return web.json_response({"error": res.message}, status=401)
        return await self._new_session(request, res.member, {"member": member_json(res.member)})

    async def guest(self, request: web.Request) -> web.Response:
        from ..ui.screens.login import guest_enabled

        if not guest_enabled(self.ctx(request)):
            raise web.HTTPForbidden(text="Guest access is not available on this service.")
        return await self._new_session(request, None, {"member": member_json(guest_member(), True)})

    async def register(self, request: web.Request) -> web.Response:
        if not self.st.enable_registration:
            raise web.HTTPForbidden(text="New memberships are not being accepted right now.")
        ip = self.ip(request)
        if not self.app.register_limiter.allow(ip):
            raise web.HTTPTooManyRequests(text="Too many new memberships from your address. Try again later.")
        data = await self.body(request)
        loc = str(data.get("location", "")).strip()[:60]
        m = await self.app.accounts.register(str(data.get("display_name", ""))[:40], str(data.get("password", ""))[:200],
                                             location_query=loc)
        await audit(self.app.db, m.member_id, "member.register.web", m.member_id, ip=ip)
        res = await self.app.accounts.authenticate(m.member_id, str(data.get("password", "")), ip=ip, protocol="web")
        member = res.member or m
        return await self._new_session(request, member, {"member": member_json(member), "new_member_id": m.member_id})

    async def logout(self, request: web.Request) -> web.Response:
        ws = request["sess"]
        if ws is not None:
            self.games.drop(ws.id)
            async with self.app.db.tx() as s:
                await s.execute(delete(WebSession).where(WebSession.id == ws.id))
        resp = web.json_response({"ok": True})
        resp.del_cookie(COOKIE, path="/")
        return resp

    async def me(self, request: web.Request) -> web.Response:
        m = request["member"]
        if m is None:
            return web.json_response({"member": None})
        unread = 0 if request["guest"] else await self.app.mail.unread_count(m.id)
        c = self.ctx(request)
        return web.json_response({"member": member_json(m, request["guest"]), "csrf": request["sess"].csrf,
                                  "unread": unread, "mode": c.mode, "now": c.now().isoformat(),
                                  "historical_year": self.st.historical_year})

    async def password(self, request: web.Request) -> web.Response:
        m = self.need(request)
        data = await self.body(request)
        old = None if m.must_change_password else str(data.get("old", ""))
        err = await self.app.accounts.change_password(m.id, old, str(data.get("new", ""))[:200])
        if err:
            raise ValueError(err)
        return web.json_response({"ok": True})

    async def account(self, request: web.Request) -> web.Response:
        m = self.need(request)
        hist = await self.app.accounts.login_history(m.id, 15)
        return web.json_response({"member": member_json(m), "session_count": m.session_count,
                                  "last_login": iso(m.last_login_at),
                                  "history": [{"at": iso(h.at), "protocol": h.protocol, "ip": h.ip, "success": h.success}
                                              for h in hist]})

    async def account_update(self, request: web.Request) -> web.Response:
        from ..services.accounts import display_name_problem

        m = self.need(request)
        data = await self.body(request)
        fields: dict[str, Any] = {}
        if "display_name" in data:
            name = str(data["display_name"]).strip()[:40]
            if (p := display_name_problem(name)) is not None:
                raise ValueError(p)
            fields["display_name"] = name
        if data.get("info_mode") in ("live", "historical", ""):
            fields["info_mode"] = data["info_mode"]
        if fields:
            await self.app.accounts.update(m.id, actor=m.member_id, **fields)
        return web.json_response({"ok": True})

    # -- highlights -------------------------------------------------------------------------------
    async def highlights(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        app, c = self.app, self.ctx(request)
        items: list[dict[str, Any]] = []
        if c.mode == "historical":
            for h in historical_items()[:4]:
                items.append({"kind": "retro", "label": "RETRO", "text": h.title, "date": h.date, "route": f"retro/{h.id}"})
        else:
            for n in await app.news.top_mixed(4):
                items.append({"kind": "news", "label": "WORLD" if n.category == "world" else "NEWS", "text": n.title,
                              "source": n.source, "route": f"article/{n.id}"})
        weather: dict[str, Any] | None = None
        try:
            loc = await asyncio.wait_for(member_location(c), 6)
            if loc is not None:
                rep, stale, _ = await asyncio.wait_for(app.weather.report(loc), 8)
                cur = rep.get("current") or {}
                per = (rep.get("periods") or [{}])[0]
                weather = {"place": loc.name, "temp": cur.get("temp"), "unit": rep.get("temp_unit"),
                           "conditions": cur.get("conditions") or "", "next": f"{per.get('name', '')}: {per.get('short', '')}",
                           "stale": stale, "provider": rep.get("provider"), "icon": icon_for(cur.get("conditions") or per.get("short") or "")}
        except Exception:  # noqa: S110 - never break the front page
            pass
        sp = None
        with contextlib.suppress(Exception):
            sp = await latest_final(c)
        feats = await app.boards.featured(1)
        game = app.config.get("featured_game", "maze") or "maze"
        anns = await app.announcements.current(c.mode)
        last, stale, _ = await app.news.category_status("national")
        unread = 0 if request["guest"] else await app.mail.unread_count(request["member"].id)
        return web.json_response({
            "date": c.now().strftime("%A, %B %d, %Y").replace(" 0", " "), "mode": c.mode, "items": items,
            "weather": weather, "sports": sp, "markets": await highlight_line(c),
            "board": {"subject": feats[0][0].subject, "board": feats[0][1], "notes": feats[0][0].post_count,
                      "route": f"topic/{feats[0][0].id}"} if feats else None,
            "game": {"key": game, "name": GAME_NAMES.get(game, "The Midnight Labyrinth")},
            "unread": unread, "news_updated": iso(last), "news_stale": stale,
            "announcement": {"title": anns[0].title, "fictional": anns[0].fictional} if anns else None})

    async def ad(self, request: web.Request) -> web.Response:
        import random

        exclude = request.query.get("exclude", "")
        ad = await self.app.ads.pick(random.Random(), int(exclude) if exclude.isdigit() else None)
        if ad is None:
            return web.json_response({"ad": None})
        return web.json_response({"ad": {"id": ad.id, "advertiser": ad.advertiser, "headline": ad.headline,
                                         "tagline": ad.tagline, "category": ad.category}})

    async def ad_page(self, request: web.Request) -> web.Response:
        ad = await self.app.ads.get(self.int_param(request, "id"))
        if ad is None or not ad.active:
            raise web.HTTPNotFound()
        await self.app.ads.count_view(ad.id)
        return web.json_response({"id": ad.id, "advertiser": ad.advertiser, "headline": ad.headline,
                                  "tagline": ad.tagline, "body": ad.body, "category": ad.category})

    # -- news -------------------------------------------------------------------------------------
    async def news_menu(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        c = self.ctx(request)
        cats = []
        for cat in CATEGORIES:
            if c.mode == "historical":
                n = len(historical_items(cat))
                cats.append({"key": cat, "title": CATEGORY_TITLES[cat].title(), "count": n, "historical": True})
            else:
                last, stale, nsrc = await self.app.news.category_status(cat)
                cats.append({"key": cat, "title": CATEGORY_TITLES[cat].title(), "sources": nsrc,
                             "updated": iso(last), "stale": stale})
        return web.json_response({"mode": c.mode, "categories": cats})

    async def news_list(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        cat = request.match_info["cat"]
        if cat not in CATEGORIES and cat != "top":
            raise web.HTTPNotFound()
        c = self.ctx(request)
        if c.mode == "historical":
            items = [{"id": h.id, "title": h.title, "date": h.date, "route": f"retro/{h.id}"}
                     for h in historical_items(None if cat == "top" else cat)]
            return web.json_response({"title": "RETROSPECTIVES" if cat == "top" else CATEGORY_TITLES[cat],
                                      "historical": True, "items": items})
        news = await (self.app.news.top_mixed(20) if cat == "top" else self.app.news.headlines(cat, 60))
        last, stale, nsrc = (None, False, 1) if cat == "top" else await self.app.news.category_status(cat)
        return web.json_response({
            "title": "TOP HEADLINES" if cat == "top" else CATEGORY_TITLES[cat], "updated": iso(last), "stale": stale,
            "sources": nsrc, "items": [{"id": n.id, "title": n.title, "source": n.source, "published": iso(n.published_at),
                                        "route": f"article/{n.id}"} for n in news]})

    async def article(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        n = await self.app.news.item(self.int_param(request, "id"))
        if n is None:
            raise web.HTTPNotFound()
        return web.json_response({"id": n.id, "title": n.title, "source": n.source, "category": n.category,
                                  "category_title": CATEGORY_TITLES.get(n.category, ""), "summary": n.summary,
                                  "url": n.url, "published": iso(n.published_at), "fetched": iso(n.fetched_at)})

    async def retro(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        i = self.int_param(request, "id")
        h = next((x for x in historical_items() if x.id == i), None)
        if h is None:
            raise web.HTTPNotFound()
        return web.json_response({"id": h.id, "title": h.title, "date": h.date, "category": h.category,
                                  "summary": h.summary, "retrospective": True})

    # -- weather ----------------------------------------------------------------------------------
    async def weather(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        q = request.query.get("q", "").strip()[:60]
        c = self.ctx(request)
        try:
            loc = await asyncio.wait_for(self.app.weather.resolve(q), 10) if q else await member_location(c)
        except (ProviderError, TimeoutError) as e:
            return web.json_response({"error": str(e) or "That place could not be found.", "unavailable": True})
        if loc is None:
            return web.json_response({"error": "Weather information is temporarily unavailable.", "unavailable": True})
        rep, stale, err = await self.app.weather.report(loc, force=request.query.get("refresh") == "1")
        rep = {k: v for k, v in rep.items() if not k.startswith("_")} | {"fetched_at": rep.get("_fetched_at")}
        rep["icon"] = icon_for((rep.get("current") or {}).get("conditions") or "")
        for p in rep.get("periods") or []:
            p["icon"] = icon_for(p.get("short") or "")
        return web.json_response({"place": loc.name, "query": q, "stale": stale, "error": err, "report": rep})

    async def weather_location(self, request: web.Request) -> web.Response:
        m = self.need(request)
        data = await self.body(request)
        q = str(data.get("q", "")).strip()[:60]
        loc = await asyncio.wait_for(self.app.weather.resolve(q), 10)
        if data.get("save_only"):
            saved = [x for x in (m.saved_locations or []) if x != q][:7] + [q]
            await self.app.accounts.update(m.id, saved_locations=saved)
        else:
            await self.app.accounts.update(m.id, location_query=q, location_name=loc.name, location_lat=loc.lat,
                                           location_lon=loc.lon, location_country=loc.country)
        return web.json_response({"ok": True, "place": loc.name})

    # -- sports -----------------------------------------------------------------------------------
    async def sports_menu(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        sp = self.app.sports
        return web.json_response({"leagues": [{"key": lg, "name": LEAGUES[lg]["name"]} for lg in sp.leagues],
                                  "note": sp.coverage_note, "premium": sp.premium,
                                  "standings": sp.premium})

    async def scoreboard(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        lg = request.match_info["league"].upper()
        if lg not in LEAGUES:
            raise web.HTTPNotFound()
        cached = await self.app.sports.scoreboard(lg)
        return web.json_response({"league": lg, "name": LEAGUES[lg]["name"], "days": cached.data.get("days", {}),
                                  "stale": cached.stale, "fetched": iso(cached.fetched_at),
                                  "note": self.app.sports.coverage_note, "source": "TheSportsDB.com",
                                  "today": date.today().isoformat()})

    async def standings(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        lg = request.match_info["league"].upper()
        if lg not in LEAGUES:
            raise web.HTTPNotFound()
        if not self.app.sports.premium:
            return web.json_response({"league": lg, "not_configured": True,
                                      "error": "Standings need a premium TheSportsDB key on this service."})
        cached = await self.app.sports.standings(lg)
        return web.json_response({"league": lg, "name": LEAGUES[lg]["name"], **cached.data, "stale": cached.stale,
                                  "fetched": iso(cached.fetched_at)})

    # -- markets ----------------------------------------------------------------------------------
    async def markets(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        fin, st = self.app.finance, self.st
        out: dict[str, Any] = {"quotes_configured": fin.quotes_configured, "quote_source": fin.quote_source if fin.quotes_configured else ""}
        try:
            fx = await fin.currencies(st.currency_base, st.currency_list)
            out["currencies"] = {**fx.data, "stale": fx.stale, "fetched": iso(fx.fetched_at)}
        except ProviderError as e:
            out["currencies"] = {"error": str(e)}
        quotes = []
        if fin.quotes_configured:
            m = request["member"]
            symbols = list(dict.fromkeys(list(st.symbol_list) + ([] if request["guest"] else list(m.watchlist or []))))[:12]
            for sym in symbols:
                try:
                    q = await fin.quote(sym)
                    quotes.append({**q.data, "stale": q.stale, "name": INDEX_PROXIES.get(sym, "")})
                except ProviderError as e:
                    quotes.append({"symbol": sym, "error": str(e)})
        out["quotes"] = quotes
        return web.json_response(out)

    async def quote(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        q = await self.app.finance.quote(request.match_info["symbol"][:12])
        return web.json_response({**q.data, "stale": q.stale, "fetched": iso(q.fetched_at)})

    async def watchlist(self, request: web.Request) -> web.Response:
        m = self.need(request)
        data = await self.body(request)
        syms = [str(x).upper().strip()[:10] for x in (data.get("symbols") or []) if str(x).strip()][:20]
        syms = [s for s in syms if s.replace(".", "").replace("-", "").isalnum()]
        await self.app.accounts.update(m.id, watchlist=syms)
        return web.json_response({"ok": True, "watchlist": syms})

    async def convert(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        try:
            amt = float(request.query.get("amount", "1"))
        except ValueError:
            raise ValueError("Enter an amount.") from None
        frm, to = request.query.get("from", "USD")[:3].upper(), request.query.get("to", "EUR")[:3].upper()
        value, day = await self.app.finance.convert(amt, frm, to)
        return web.json_response({"amount": amt, "from": frm, "to": to, "value": value, "date": day,
                                  "source": "European Central Bank reference rates via Frankfurter"})

    async def calc(self, request: web.Request) -> web.Response:
        q = request.query
        try:
            if q.get("type") == "loan":
                v = loan_payment(float(q["principal"]), float(q["rate"]), float(q["years"]))
            else:
                v = future_value(float(q["present"]), float(q["monthly"]), float(q["rate"]), float(q["years"]))
        except (KeyError, ValueError, ZeroDivisionError):
            raise ValueError("Fill in every number.") from None
        return web.json_response({"value": round(v, 2)})

    # -- mail -------------------------------------------------------------------------------------
    async def mail_folder(self, request: web.Request) -> web.Response:
        m = self.need(request)
        folder = request.match_info["folder"]
        if folder not in ("inbox", "sent", "drafts"):
            raise web.HTTPNotFound()
        msgs = await self.app.mail.folder(m.id, folder, request.query.get("q", "")[:40])
        out = []
        for x in msgs:
            sender = x.sender.member_id if x.sender else ""
            out.append({"id": x.id, "subject": x.subject, "from": sender, "from_name": x.sender.display_name if x.sender else "",
                        "to": x.to_ids, "at": iso(x.created_at), "read": x.is_read})
        return web.json_response({"folder": folder, "messages": out, "unread": await self.app.mail.unread_count(m.id),
                                  "limit": self.app.mail.mailbox_limit})

    async def mail_read(self, request: web.Request) -> web.Response:
        m = self.need(request)
        x = await self.app.mail.get(m.id, self.int_param(request, "id"))
        if x is None:
            raise web.HTTPNotFound()
        return web.json_response({"id": x.id, "folder": x.folder, "subject": x.subject, "body": x.body, "to": x.to_ids,
                                  "from": x.sender.member_id if x.sender else "",
                                  "from_name": x.sender.display_name if x.sender else "", "at": iso(x.created_at)})

    async def mail_send(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        draft = d.get("draft_id")
        delivered = await self.app.mail.send(m, str(d.get("to", ""))[:200], str(d.get("subject", ""))[:80],
                                             str(d.get("body", ""))[:8000], draft_id=int(draft) if draft else None)
        return web.json_response({"delivered": delivered})

    async def mail_draft(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        draft = d.get("draft_id")
        i = await self.app.mail.save_draft(m, str(d.get("to", ""))[:200], str(d.get("subject", ""))[:80],
                                           str(d.get("body", ""))[:8000], draft_id=int(draft) if draft else None)
        return web.json_response({"draft_id": i})

    async def mail_delete(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        ok = await self.app.mail.delete(m.id, int(d.get("id", 0)))
        return web.json_response({"ok": ok})

    async def directory(self, request: web.Request) -> web.Response:
        self.need(request)
        found = await self.app.accounts.search(request.query.get("q", "")[:40], 100)
        return web.json_response({"members": [{"member_id": x.member_id, "display_name": x.display_name}
                                              for x in found if x.status == "active"]})

    async def profile(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        x = await self.app.accounts.get(normalize_id(request.match_info["mid"]))
        if x is None or x.status != "active":
            raise web.HTTPNotFound()
        return web.json_response({"member_id": x.member_id, "display_name": x.display_name, "role": x.role,
                                  "since": iso(x.created_at), "profile": x.profile or "",
                                  "location": x.location_name or ""})

    # -- boards -----------------------------------------------------------------------------------
    async def boards(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        rows = await self.app.boards.boards()
        return web.json_response({"boards": [{"id": b.id, "name": b.name, "description": b.description, "topics": t,
                                              "posts": p} for b, t, p in rows]})

    async def board_topics(self, request: web.Request) -> web.Response:
        m = self.need(request, member=False)
        b = await self.app.boards.board(self.int_param(request, "id"))
        if b is None or not b.active:
            raise web.HTTPNotFound()
        rows = await self.app.boards.topics(b.id, None if request["guest"] else m.id, request.query.get("q", "")[:40])
        return web.json_response({"board": {"id": b.id, "name": b.name, "description": b.description},
                                  "topics": [{"id": r.topic.id, "subject": r.topic.subject, "notes": r.topic.post_count,
                                              "author": r.topic.author.member_id if r.topic.author else "", "last": iso(r.topic.last_post_at), "unread": r.unread,
                                              "pinned": r.topic.pinned, "locked": r.topic.locked} for r in rows]})

    async def topic(self, request: web.Request) -> web.Response:
        m = self.need(request, member=False)
        t = await self.app.boards.topic(self.int_param(request, "id"))
        if t is None:
            raise web.HTTPNotFound()
        b = await self.app.boards.board(t.board_id)
        if b is None or not b.active:
            raise web.HTTPNotFound()
        posts = await self.app.boards.posts(t.id)
        if not request["guest"]:
            await self.app.boards.mark_read(m.id, t.id)
        mod = m.role in ("moderator", "sysop") and not request["guest"]
        return web.json_response({
            "topic": {"id": t.id, "subject": t.subject, "pinned": t.pinned, "locked": t.locked},
            "board": {"id": b.id, "name": b.name}, "moderator": mod,
            "posts": [{"id": p.id, "number": p.number, "author": p.author.member_id if p.author else "",
                       "author_name": p.author.display_name if p.author else "", "at": iso(p.created_at),
                       "deleted": p.deleted, "body": "" if p.deleted and not mod else p.body} for p in posts]})

    async def new_topic(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        t = await self.app.boards.new_topic(m, self.int_param(request, "id"), str(d.get("subject", ""))[:80],
                                           str(d.get("body", ""))[:8000])
        return web.json_response({"topic_id": t.id})

    async def reply(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        p = await self.app.boards.reply(m, self.int_param(request, "id"), str(d.get("body", ""))[:8000])
        return web.json_response({"post_id": p.id, "number": p.number})

    async def topic_flags(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        await self.app.boards.set_topic_flags(m, self.int_param(request, "id"),
                                              pinned=d.get("pinned") if isinstance(d.get("pinned"), bool) else None,
                                              locked=d.get("locked") if isinstance(d.get("locked"), bool) else None)
        return web.json_response({"ok": True})

    async def topic_delete(self, request: web.Request) -> web.Response:
        m = self.need(request)
        await self.app.boards.delete_topic(m, self.int_param(request, "id"))
        return web.json_response({"ok": True})

    async def post_moderate(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        await self.app.boards.moderate_post(m, self.int_param(request, "id"), bool(d.get("deleted")))
        return web.json_response({"ok": True})

    # -- shopping (simulation) --------------------------------------------------------------------
    async def shop(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        return web.json_response({"departments": [{"key": k, "name": n} for k, n in ShopService.departments()],
                                  "simulated": True})

    async def department(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        dept = request.match_info["dept"]
        names = dict(ShopService.departments())
        if dept not in names:
            raise web.HTTPNotFound()
        ps = await self.app.shop.products(dept)
        return web.json_response({"key": dept, "name": names[dept],
                                  "products": [{"id": p.id, "sku": p.sku, "name": p.name, "price_cents": p.price_cents,
                                                "description": p.description} for p in ps]})

    async def cart(self, request: web.Request) -> web.Response:
        m = self.need(request)
        items = await self.app.shop.cart(m.id)
        return web.json_response({"items": [{"product_id": c.product_id, "name": c.product.name, "qty": c.qty,
                                             "price_cents": c.product.price_cents} for c in items],
                                  "shipping": {"standard": 495, "express": 1295}})

    async def cart_add(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        qty = max(1, min(9, int(d.get("qty", 1))))
        await self.app.shop.add(m.id, int(d.get("product_id", 0)), qty)
        return web.json_response({"ok": True})

    async def cart_remove(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        await self.app.shop.remove(m.id, int(d.get("product_id", 0)))
        return web.json_response({"ok": True})

    async def checkout(self, request: web.Request) -> web.Response:
        m = self.need(request)
        d = await self.body(request)
        ship = "express" if d.get("ship") == "express" else "standard"
        o = await self.app.shop.checkout(m.id, ship)
        if o is None:
            raise ValueError("Your cart is empty.")
        return web.json_response({"order_id": o.id, "total_cents": o.total_cents, "simulated": True})

    async def orders(self, request: web.Request) -> web.Response:
        m = self.need(request)
        os_ = await self.app.shop.orders(m.id)
        return web.json_response({"orders": [{"id": o.id, "at": iso(o.created_at), "total_cents": o.total_cents,
                                              "items": o.items, "ship": o.ship_method} for o in os_]})

    # -- games ------------------------------------------------------------------------------------
    async def games_menu(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        return web.json_response({"games": [{"key": k, "name": n, "description": dsc} for k, n, dsc in GAMES],
                                  "featured": self.app.config.get("featured_game", "maze") or "maze"})

    async def scores(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        game = request.match_info["game"]
        if game not in GAME_NAMES:
            raise web.HTTPNotFound()
        day = request.query.get("day", "")[:10] if game == "daily" else ""
        if game == "daily" and not day:
            day = self.ctx(request).now().date().isoformat()
        top = await self.app.scores.top(game, 10, day=day)
        return web.json_response({"game": game, "name": GAME_NAMES[game], "day": day,
                                  "scores": [{"member_id": h.member.member_id if h.member else "",
                                              "name": h.member.display_name if h.member else "", "score": h.score,
                                              "detail": h.detail, "at": iso(h.created_at)} for h in top]})

    async def game_start(self, request: web.Request) -> web.Response:
        m = self.need(request, member=False)
        kind = request.match_info["game"]
        if kind not in GAME_NAMES:
            raise web.HTTPNotFound()
        day = ""
        if kind == "daily":
            day = self.ctx(request).now().date().isoformat()
            if not request["guest"] and await self.app.scores.played_today("daily", m.id, day):
                return web.json_response({"already_played": True, "day": day})
        g = new_game(kind, chips=m.blackjack_chips if not request["guest"] else 500, day=day)
        self.games.put(request["sess"].id, kind, g)
        return web.json_response(g.view())

    async def game_act(self, request: web.Request) -> web.Response:
        m = self.need(request, member=False)
        kind = request.match_info["game"]
        g = self.games.get(request["sess"].id, kind) if request["sess"] else None
        if g is None:
            raise GameError("That game has ended. Start a new one.")
        data = await self.body(request)
        res: Result | None = g.act(data)
        recorded = False
        if kind == "blackjack" and not request["guest"]:
            await self.app.accounts.update(m.id, blackjack_chips=g.chips)
        if res is not None:
            if not request["guest"]:
                await self.app.scores.record(res.game, m, res.score, res.detail, res.day)
                recorded = True
            if kind == "blackjack":
                self.games.drop(request["sess"].id, kind)
        return web.json_response({**g.view(), "recorded": recorded, "final": res.score if res else None})

    # -- service ----------------------------------------------------------------------------------
    async def announcements(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        anns = await self.app.announcements.current(self.ctx(request).mode)
        return web.json_response({"announcements": [{"id": a.id, "title": a.title, "body": a.body,
                                                     "fictional": a.fictional, "at": iso(a.created_at)} for a in anns]})

    async def stats(self, request: web.Request) -> web.Response:
        self.need(request, member=False)
        from sqlalchemy import func

        from ..db.models import Mail, Post, Topic

        async with self.app.db.session() as s:
            members = (await s.execute(select(func.count()).select_from(Member))).scalar_one()
            topics = (await s.execute(select(func.count()).select_from(Topic))).scalar_one()
            posts = (await s.execute(select(func.count()).select_from(Post))).scalar_one()
            mail = (await s.execute(select(func.count()).select_from(Mail))).scalar_one()
            web_sessions = (await s.execute(select(func.count()).select_from(WebSession)
                                            .where(WebSession.last_seen > utcnow() - timedelta(minutes=15)))).scalar_one()
        return web.json_response({"members": members, "topics": topics, "posts": posts, "mail": mail,
                                  "browser_sessions": web_sessions, "version": __version__,
                                  "uptime_seconds": int(time.time() - (self.app.started_at or time.time()))})

    # -- administration ---------------------------------------------------------------------------
    async def admin_members(self, request: web.Request) -> web.Response:
        self.need_role(request, "sysop")
        found = await self.app.accounts.search(request.query.get("q", "")[:40], 200)
        return web.json_response({"members": [{"member_id": x.member_id, "display_name": x.display_name, "role": x.role,
                                               "status": x.status, "last_login": iso(x.last_login_at),
                                               "locked": bool(x.locked_until and x.locked_until > utcnow())}
                                              for x in found]})

    async def admin_member_action(self, request: web.Request) -> web.Response:
        actor = self.need_role(request, "sysop")
        target = await self.app.accounts.get(normalize_id(request.match_info["mid"]))
        if target is None or target.member_id == GUEST_ID:
            raise web.HTTPNotFound()
        d = await self.body(request)
        action = d.get("action")
        if action == "reset":
            temp = await self.app.accounts.admin_reset_password(actor.member_id, target.member_id)
            return web.json_response({"temporary_password": temp})
        if target.id == actor.id and action in ("suspend", "role"):
            raise ValueError("You cannot change your own role or suspend yourself here.")
        if action == "suspend":
            await self.app.accounts.update(target.id, actor=actor.member_id, status="suspended")
            async with self.app.db.tx() as s:
                await s.execute(delete(WebSession).where(WebSession.member_pk == target.id))
        elif action == "reactivate":
            await self.app.accounts.update(target.id, actor=actor.member_id, status="active")
        elif action == "unlock":
            await self.app.accounts.update(target.id, actor=actor.member_id, locked_until=None)
            await audit(self.app.db, actor.member_id, "member.unlock", target.member_id)
        elif action == "role" and d.get("role") in ("member", "moderator", "sysop"):
            await self.app.accounts.update(target.id, actor=actor.member_id, role=d["role"])
        else:
            raise ValueError("Unknown action.")
        return web.json_response({"ok": True})

    async def admin_audit(self, request: web.Request) -> web.Response:
        self.need_role(request, "sysop")
        from ..db.models import AuditLog

        async with self.app.db.session() as s:
            rows = list((await s.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(100))).scalars())
        return web.json_response({"entries": [{"at": iso(a.at), "actor": a.actor, "action": a.action, "target": a.target,
                                               "detail": a.detail} for a in rows]})

    async def admin_health(self, request: web.Request) -> web.Response:
        self.need_role(request, "sysop")
        health = await self.app.store.health()
        sources = await self.app.news.sources()
        return web.json_response({
            "providers": [{"name": h.name, "last_ok": iso(h.last_ok_at), "last_attempt": iso(h.last_attempt_at),
                           "error": h.last_error, "failures": h.consecutive_failures} for h in health],
            "feeds": [{"name": f.name, "category": f.category, "enabled": f.enabled, "last_ok": iso(f.last_ok_at),
                       "error": f.last_error, "failures": f.fail_count} for f in sources]})

    async def admin_announce(self, request: web.Request) -> web.Response:
        actor = self.need_role(request, "sysop")
        d = await self.body(request)
        title = str(d.get("title", "")).strip()[:80]
        body = str(d.get("body", "")).strip()[:4000]
        if not title or not body:
            raise ValueError("A title and text are both required.")
        mode = d.get("mode") if d.get("mode") in ("all", "live", "historical") else "all"
        days = d.get("days")
        ends = utcnow() + timedelta(days=int(days)) if str(days or "").isdigit() and int(days) > 0 else None
        a = await self.app.announcements.save(actor.member_id, None, title=title, body=body, mode=mode, active=True,
                                              ends_at=ends)
        return web.json_response({"id": a.id})


ICON_WORDS = [("thunder", "storm"), ("storm", "storm"), ("snow", "snow"), ("sleet", "snow"), ("flurr", "snow"),
              ("ice", "snow"), ("rain", "rain"), ("shower", "rain"), ("drizzle", "rain"), ("fog", "fog"),
              ("haze", "fog"), ("mist", "fog"), ("smoke", "fog"), ("wind", "wind"), ("breez", "wind"),
              ("partly", "partly"), ("mostly sunny", "partly"), ("mostly clear", "partly"), ("cloud", "cloudy"),
              ("overcast", "cloudy"), ("sun", "sun"), ("clear", "sun"), ("fair", "sun")]


def icon_for(text: str) -> str:
    t = (text or "").lower()
    for word, icon in ICON_WORDS:
        if word in t:
            return icon
    return "partly" if t else "none"
