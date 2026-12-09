"""Browser front end: JSON API, session security, and one account shared across browser/SSH/Telnet."""

from __future__ import annotations

import asyncio
import re
import time

import asyncssh
import pytest
from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

from conftest import sign_on, wait_until
from prodigy_revival.web.server import COOKIE, WebServer
from termclient import TermClient

pytestmark = pytest.mark.e2e

XRW = {"X-Requested-With": "prodigy"}


class Browser:
    """A minimal browser: keeps the session cookie and sends the CSRF header like app.js does."""

    def __init__(self, client: TestClient):
        self.c = client
        self.csrf = ""

    async def get(self, path: str, status: int = 200):
        r = await self.c.get(path)
        assert r.status == status, (path, r.status, await r.text())
        return await r.json() if r.content_type == "application/json" else await r.text()

    async def post(self, path: str, body: dict | None = None, status: int = 200, headers: dict | None = None):
        h = dict(XRW)
        if self.csrf:
            h["X-CSRF-Token"] = self.csrf
        h.update(headers or {})
        r = await self.c.post(path, json=body or {}, headers=h)
        txt = await r.text()
        assert r.status == status, (path, r.status, txt)
        data = await r.json() if r.content_type == "application/json" else txt
        if isinstance(data, dict) and data.get("csrf"):
            self.csrf = data["csrf"]
        return data

    async def login(self, mid: str, pw: str):
        return await self.post("/api/login", {"member_id": mid, "password": pw})


@pytest.fixture
async def web(running):
    app, _srv = running
    ws = WebServer(app)
    clients: list[TestClient] = []

    async def browser() -> Browser:
        c = TestClient(TestServer(ws.build()), cookie_jar=CookieJar(unsafe=True))
        await c.start_server()
        clients.append(c)
        return Browser(c)

    yield app, browser
    for c in clients:
        await c.close()


async def test_static_page_and_security_headers(web):
    _app, browser = web
    b = await browser()
    r = await b.c.get("/")
    assert r.status == 200
    html = await r.text()
    assert "/static/app.js" in html
    csp = r.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "script-src 'self'" in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert (await b.get("/healthz")) is not None
    for f in ("app.js", "art.js", "style.css"):
        assert (await b.c.get(f"/static/{f}")).status == 200
    assert (await b.c.get("/static/../server.py")).status in (403, 404)


async def test_login_session_and_logout(web):
    _app, browser = web
    b = await browser()
    assert (await b.get("/api/me"))["member"] is None
    await b.get("/api/highlights", status=401)
    r = await b.post("/api/login", {"member_id": "SYSOP01A", "password": "wrong-password"}, status=401)
    assert "error" in r
    raw = await b.c.post("/api/login", json={"member_id": "sysop01a", "password": "sysop-password-1"}, headers=XRW)
    assert raw.status == 200  # member IDs are case-insensitive
    r = await raw.json()
    b.csrf = r["csrf"]
    assert r["member"]["member_id"] == "SYSOP01A"
    sc = raw.headers["Set-Cookie"]
    assert sc.startswith(COOKIE + "=") and "HttpOnly" in sc and "SameSite=Strict" in sc
    me = await b.get("/api/me")
    assert me["member"]["role"] == "sysop"
    h = await b.get("/api/highlights")
    assert "Weather information" not in str(h) or h["weather"] is None  # providers offline: no invented weather
    # sign-ons through the browser appear in the same login history as Telnet/SSH
    acct = await b.get("/api/account")
    assert any(x["protocol"] == "web" and x["success"] for x in acct["history"])
    await b.post("/api/logout")
    await b.get("/api/highlights", status=401)


async def test_csrf_and_cross_origin_refused(web):
    _app, browser = web
    b = await browser()
    # pre-login POST without the custom header (what a plain cross-site form would send) is refused
    r = await b.c.post("/api/login", json={"member_id": "SYSOP01A", "password": "sysop-password-1"})
    assert r.status == 403
    r = await b.c.post("/api/login", json={"member_id": "SYSOP01A", "password": "sysop-password-1"},
                       headers={**XRW, "Origin": "https://evil.example"})
    assert r.status == 403
    await b.login("SYSOP01A", "sysop-password-1")
    good = b.csrf
    b.csrf = "not-the-token"
    await b.post("/api/mail/send", {"to": "SYSOP01A", "subject": "x", "body": "y"}, status=403)
    b.csrf = ""
    await b.post("/api/mail/send", {"to": "SYSOP01A", "subject": "x", "body": "y"}, status=403)
    b.csrf = good
    await b.post("/api/mail/send", {"to": "SYSOP01A", "subject": "x", "body": "y"})


async def test_session_token_is_hashed_and_rotated(web):
    app, browser = web
    from sqlalchemy import select

    from prodigy_revival.db.models import WebSession

    b = await browser()
    await b.post("/api/guest")
    first = b.c.session.cookie_jar.filter_cookies(b.c.make_url("/"))[COOKIE].value
    await b.login("SYSOP01A", "sysop-password-1")
    second = b.c.session.cookie_jar.filter_cookies(b.c.make_url("/"))[COOKIE].value
    assert first != second  # no session fixation
    async with app.db.tx() as s:
        ids = (await s.execute(select(WebSession.id))).scalars().all()
    assert second not in ids and first not in ids and len(ids) == 1  # only hashes are stored


async def test_idle_session_expires(web):
    app, browser = web
    b = await browser()
    await b.login("SYSOP01A", "sysop-password-1")
    app.settings.web_idle_minutes = 0
    await asyncio.sleep(0.05)
    await b.get("/api/highlights", status=401)


async def test_guest_is_read_only(web):
    _app, browser = web
    b = await browser()
    await b.post("/api/guest")
    assert (await b.get("/api/me"))["member"]["guest"]
    await b.get("/api/highlights")
    await b.get("/api/boards")
    await b.post("/api/mail/send", {"to": "SYSOP01A", "subject": "x", "body": "y"}, status=403)
    await b.post("/api/boards/1/topics", {"subject": "hi", "body": "there"}, status=403)


async def test_register_and_password_change_work_everywhere(web):
    app, browser = web
    b = await browser()
    r = await b.post("/api/register", {"display_name": "Webby Newcomer", "password": "web-password-1", "location": ""})
    mid = r["new_member_id"]
    assert re.fullmatch(r"[A-Z]{4}\d\d[A-Z]", mid)
    await b.post("/api/password", {"old": "web-password-1", "new": "web-password-2"})
    c = await sign_on(app.settings.telnet_port, mid, "web-password-2")  # same account over Telnet
    assert "Webby Newcomer" in c.text() or "TODAY'S HIGHLIGHTS" in c.text()
    await c.close()


async def test_member_text_is_returned_as_data_not_markup(web):
    _app, browser = web
    b = await browser()
    await b.login("SYSOP01A", "sysop-password-1")
    evil = '<script>alert(1)</script><img src=x onerror=alert(2)>'
    t = await b.post("/api/boards/1/topics", {"subject": evil[:60], "body": evil})
    d = await b.get(f"/api/topics/{t['topic_id']}")
    assert d["posts"][0]["body"] == evil  # stored verbatim; app.js only ever sets textContent
    js = (await (await b.c.get("/static/app.js")).text())
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "eval(" not in js


async def test_games_scores_are_shared(web):
    app, browser = web
    b = await browser()
    await b.login("SYSOP01A", "sysop-password-1")
    v = await b.post("/api/games/scramble/start")
    for _ in range(40):
        if v.get("done"):
            break
        v = await b.post("/api/games/scramble/act", {"guess": "zzzz"})
    assert v["done"] and v["recorded"]
    top = await app.scores.top("scramble", 10)
    assert any(s.member.member_id == "SYSOP01A" for s in top)  # the same table the terminal reads
    v = await b.post("/api/games/maze/start")
    v2 = await b.post("/api/games/maze/act", {"action": "right"})
    assert v2["facing"] == (v["facing"] + 1) % 4
    v = await b.post("/api/games/blackjack/start")
    v = await b.post("/api/games/blackjack/act", {"action": "deal", "bet": 10})
    assert v["phase"] in ("play", "done") and len(v["player"]) == 2
    await b.post("/api/games/blackjack/act", {"action": "deal", "bet": 10**9}, status=400)


async def test_providers_offline_never_break_pages(web):
    _app, browser = web
    b = await browser()
    await b.login("SYSOP01A", "sysop-password-1")
    for path in ("/api/highlights", "/api/news", "/api/news/top", "/api/weather", "/api/sports", "/api/sports/NFL",
                 "/api/markets", "/api/shop", "/api/games", "/api/announcements", "/api/stats", "/api/admin/health"):
        await b.get(path)
    w = await b.get("/api/weather")
    assert w.get("report") is None and w.get("error")  # says so; does not invent observations


async def test_cross_interface_workflow(web):
    """Telnet creates the member; the browser posts; SSH reads it; Telnet replies; the browser reads the reply.
    Mail from the browser lights NEW MAIL in a Telnet session."""
    app, browser = web
    # 1. create a member through Telnet
    c = await TermClient().connect("127.0.0.1", app.settings.telnet_port)
    await c.wait_for("Member ID", 10)
    await c.line("NEW")
    await c.wait_for("display name", 10)
    await c.line("Tina Telnet")
    await c.wait_for("Choose a password", 10)
    await c.line("tina-password-1")
    await c.wait_for("again", 10)
    await c.line("tina-password-1")
    await c.wait_for("ZIP code or city", 10)
    await c.line("")
    t = await c.wait_for("Your MEMBER ID is", 15)
    mid = re.search(r"\b([A-Z]{4}\d\d[A-Z])\b", t).group(1)
    await c.line(mid)
    await c.wait_for("SIGN-ON COMPLETE", 15)
    await c.close()

    # 2. log in through the browser and 3. post a topic on the Computers board
    b = await browser()
    await b.login(mid, "tina-password-1")
    boards = (await b.get("/api/boards"))["boards"]
    comp = next(x for x in boards if x["name"].upper().startswith("COMPUTERS"))
    t = await b.post(f"/api/boards/{comp['id']}/topics", {"subject": "Hello from the browser", "body": "Posted with a mouse."})
    topic_id = t["topic_id"]

    # 4. read it through SSH
    async with asyncssh.connect("127.0.0.1", app.settings.ssh_port, username="x", known_hosts=None,
                                password=None, client_keys=None) as conn:
        proc = await conn.create_process(term_type="xterm", term_size=(80, 25), encoding=None)

        async def until(needle: bytes, timeout: float = 15) -> bytes:
            buf, end = b"", time.monotonic() + timeout
            while needle not in buf:
                assert time.monotonic() < end, f"SSH: timed out waiting for {needle!r}"
                buf += await asyncio.wait_for(proc.stdout.read(8192), timeout)
            return buf

        await until(b"Member ID")
        proc.stdin.write(b"SYSOP01A\rsysop-password-1\r")
        await until(b"SIGN-ON COMPLETE")
        proc.stdin.write(b" ")
        await until(b"HIGHLIGHTS")
        await asyncio.sleep(0.5)
        proc.stdin.write(b"j")
        await until(b"Word:")
        proc.stdin.write(b"BOARDS\r")
        await until(b"BULLETIN BOARDS")
        proc.stdin.write(b"2")  # Computers is the second board, as in the Telnet tests
        buf = await until(b"Hello from the browser")
        assert b"Hello from the browser" in buf
        proc.close()

    # 5. reply through Telnet
    c = await sign_on(app.settings.telnet_port, "SYSOP01A", "sysop-password-1")
    await c.send("j")
    await c.wait_for("Word:")
    await c.line("BOARDS")
    await c.wait_for("BULLETIN BOARDS")
    await c.send("2")
    await c.wait_for("Hello from the browser")
    await c.send("1")
    await c.wait_for("Posted with a mouse")
    await c.send("r")
    await c.wait_for("Type your message")
    await c.send("Replying from a Telnet terminal.")
    await c.send("\x1b")
    await c.wait_for("FINISHED?")
    await c.send("s")
    await c.wait_for("#2")

    # 6. read the reply in the browser
    d = await b.get(f"/api/topics/{topic_id}")
    assert [p["body"] for p in d["posts"]][-1] == "Replying from a Telnet terminal."
    assert d["posts"][-1]["author"] == "SYSOP01A"

    # browser mail reaches the Telnet session (a different code path: the cross-process watcher)
    for s in app.hub.by_member("SYSOP01A"):
        s.unread_mail = 0
    await b.post("/api/mail/send", {"to": "SYSOP01A", "subject": "From the web", "body": "Hi from the browser!"})
    await c.wait_for("NEW MAIL", 25)
    await c.close()
    # and the Telnet member's inbox is the browser's inbox
    b2 = await browser()
    await b2.login("SYSOP01A", "sysop-password-1")
    inbox = await b2.get("/api/mail/folder/inbox")
    assert any(m["subject"] == "From the web" for m in inbox["messages"])
    await wait_until(lambda: True)
