"""One connected member: input, output, idle handling and notifications."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from datetime import datetime
from typing import TYPE_CHECKING

from ..db.models import Ad, Member
from ..net.terminal import Terminal
from ..term.canvas import Canvas
from ..term.keys import Key, KeyParser
from ..term.renderer import Renderer

if TYPE_CHECKING:
    from ..app import App

log = logging.getLogger(__name__)

EOF_KEY = Key("eof")
NOTIFY_KEY = Key("notify")
RESIZE_KEY = Key("resize")
BBS_TERMS = ("syncterm", "ansi", "ansi-bbs", "netrunner", "pc-ansi", "scoansi", "qodem", "mtelnet")


class Disconnect(Exception):
    pass


class Session:
    def __init__(self, app: App, term: Terminal) -> None:
        self.app = app
        self.term = term
        self.sid = 0
        self.member: Member | None = None
        self.connected_at = time.time()
        self.last_input = time.monotonic()
        self.rng = random.Random()
        self.charset = self._guess_charset()
        self.parser = KeyParser(self.charset)
        self.renderer = Renderer(80, self.layout_height, self.charset, "ansi", True)
        self._keys: asyncio.Queue[Key] = asyncio.Queue(maxsize=512)
        self._reader: asyncio.Task | None = None
        self.notices: list[tuple[str, object]] = []
        self.unread_mail = 0
        self.mode = app.settings.default_mode
        self.ad: Ad | None = None
        self.path_index = -1
        self.location: str = ""
        self.screen_title = ""
        self.kicked = ""
        self.game_invite: object | None = None
        term.on_resize = self._on_resize

    # -- terminal capabilities -------------------------------------------------------------------
    def _guess_charset(self) -> str:
        tt = (self.term.term_type or "").lower()
        if any(t in tt for t in BBS_TERMS):
            return "cp437"
        return "utf-8"

    @property
    def layout_height(self) -> int:
        return 25 if self.term.height >= 25 else 24

    @property
    def plain(self) -> bool:
        return self.renderer.mode == "plain"

    def apply_preferences(self) -> None:
        m = self.member
        if m is None:
            return
        cs = m.term_charset if m.term_charset in ("cp437", "utf-8", "ascii") else self._guess_charset()
        self.set_terminal(cs, m.term_mode or "ansi", m.term_color)
        if m.info_mode in ("live", "historical"):
            self.mode = m.info_mode

    def set_terminal(self, charset: str, mode: str = "ansi", color: bool = True) -> None:
        self.charset = charset
        self.parser.set_charset(charset)
        self.renderer = Renderer(80, self.layout_height, charset, mode, color)

    def _on_resize(self, w: int, h: int) -> None:
        self.renderer.height = self.layout_height
        self.renderer.invalidate()
        with contextlib.suppress(asyncio.QueueFull):
            self._keys.put_nowait(RESIZE_KEY)

    # -- time ---------------------------------------------------------------------------------------
    def now(self) -> datetime:
        """Local 'service' time. In historical mode the year is shifted to the simulated year."""
        n = datetime.now(self.app.tz)
        if self.mode == "historical":
            try:
                return n.replace(year=self.app.settings.historical_year)
            except ValueError:  # Feb 29
                return n.replace(year=self.app.settings.historical_year, day=28)
        return n

    # -- input --------------------------------------------------------------------------------------
    def start_reader(self) -> None:
        self._reader = asyncio.create_task(self._read_loop(), name=f"reader:{self.term.peer}")

    async def _read_loop(self) -> None:
        try:
            while True:
                try:
                    if self.parser.pending_escape:
                        data = await asyncio.wait_for(self.term.read(), timeout=0.12)
                    else:
                        data = await self.term.read()
                except TimeoutError:
                    for k in self.parser.flush():
                        await self._keys.put(k)
                    continue
                if not data:
                    break
                for k in self.parser.feed(data):
                    if self._keys.full():  # a flood of input: drop it rather than grow memory
                        continue
                    self._keys.put_nowait(k)
        except (ConnectionError, OSError, asyncio.CancelledError):
            pass
        finally:
            with contextlib.suppress(asyncio.QueueFull):
                self._keys.put_nowait(EOF_KEY)

    async def read_key(self, timeout: float | None = None) -> Key | None:
        """Next key, or None if ``timeout`` elapses. Raises Disconnect on hang-up or idle timeout."""
        idle_limit = self.app.settings.session_timeout if self.member else self.app.settings.login_timeout
        deadline = time.monotonic() + timeout if timeout is not None else None
        while True:
            if self.kicked:
                raise Disconnect(self.kicked)
            now = time.monotonic()
            idle_left = idle_limit - (now - self.last_input)
            if idle_left <= 0:
                await self.say_goodbye("You have been signed off after a period of inactivity.")
                raise Disconnect("idle")
            wait = idle_left
            if deadline is not None:
                wait = min(wait, deadline - now)
                if wait <= 0:
                    return None
            try:
                k = await asyncio.wait_for(self._keys.get(), timeout=max(0.01, wait))
            except TimeoutError:
                continue
            if k is EOF_KEY:
                raise Disconnect("hangup")
            if k.name == "interrupt" and self.member is None:
                raise Disconnect("interrupt")
            if k is NOTIFY_KEY or k is RESIZE_KEY:
                return k
            self.last_input = time.monotonic()
            if k.name == "redraw":
                self.renderer.invalidate()
                return RESIZE_KEY
            return k

    def notify(self, kind: str, payload: object = None) -> None:
        """Called from other sessions/tasks: wake this session so it can redraw."""
        self.notices.append((kind, payload))
        if kind == "mail":
            self.unread_mail += 1
        with contextlib.suppress(asyncio.QueueFull):
            self._keys.put_nowait(NOTIFY_KEY)

    def pop_notices(self, kind: str) -> list[object]:
        out = [p for k, p in self.notices if k == kind]
        self.notices = [(k, p) for k, p in self.notices if k != kind]
        return out

    # -- output -------------------------------------------------------------------------------------
    async def present(self, canvas: Canvas) -> None:
        data = self.renderer.render(canvas)
        if data:
            self.term.write(data)
            await self.term.drain()

    def raw(self, text: str) -> None:
        """Write text outside the canvas (used only by plain-mode line input)."""
        from ..term.renderer import encode_text

        self.term.write(encode_text(text, self.charset))

    async def say_goodbye(self, message: str) -> None:
        with contextlib.suppress(Exception):
            self.term.write(b"\x1b[0m\x1b[?25h\x1b[?7h\r\n\r\n" if not self.plain else b"\r\n")
            self.raw(message + "\r\n")
            await self.term.drain()

    async def close(self) -> None:
        if self._reader:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reader
        with contextlib.suppress(Exception):
            if not self.plain:
                self.term.write(b"\x1b[0m\x1b[?25h\x1b[?7h\r\n")
            await self.term.drain()
        await self.term.close()

    # -- helpers ------------------------------------------------------------------------------------
    async def refresh_mail_count(self) -> None:
        if self.member is not None and self.member.member_id != "GUEST":
            self.unread_mail = await self.app.mail.unread_count(self.member.id)

    async def next_ad(self) -> Ad | None:
        self.ad = await self.app.ads.pick(self.rng, exclude=self.ad.id if self.ad else None)
        return self.ad

    @property
    def is_guest(self) -> bool:
        return self.member is not None and self.member.member_id == "GUEST"
