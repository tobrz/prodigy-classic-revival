"""Telnet and SSH listeners and the per-connection session lifecycle."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import Counter
from pathlib import Path

import asyncssh

from ..app import App
from ..ui import navigator
from ..ui.screens.highlights import Highlights
from ..ui.screens.login import confirmation, sign_on
from ..ui.session import Disconnect, Session
from .terminal import QueueTerminal, TelnetTerminal, Terminal

log = logging.getLogger(__name__)


class Server:
    def __init__(self, app: App) -> None:
        self.app = app
        self.per_ip: Counter[str] = Counter()
        self.tasks: set[asyncio.Task] = set()
        self._servers: list = []
        self.closing = False

    # -- session lifecycle -------------------------------------------------------------------------
    async def handle(self, term: Terminal) -> None:
        app = self.app
        ip = term.peer
        if self.closing:
            term.write(b"\r\nThe service is shutting down. Please call again soon.\r\n")
            await term.close()
            return
        if len(app.hub.sessions) >= app.settings.max_connections:
            term.write(b"\r\nAll lines are busy. Please try again later.\r\n")
            await term.drain()
            await term.close()
            log.warning("connection refused: max connections", extra={"ip": ip})
            return
        if self.per_ip[ip] >= app.settings.max_connections_per_ip:
            term.write(b"\r\nToo many connections from your address.\r\n")
            await term.drain()
            await term.close()
            log.warning("connection refused: per-ip limit", extra={"ip": ip})
            return
        self.per_ip[ip] += 1
        s = Session(app, term)
        s.mode = app.config.get("default_mode") or app.settings.default_mode
        s.sid = app.hub.add(s)
        started = time.monotonic()
        log.info("connect", extra={"sid": s.sid, "ip": ip, "proto": term.protocol, "term": term.term_type,
                                   "size": f"{term.width}x{term.height}"})
        reason = "signed off"
        try:
            s.start_reader()
            member = await sign_on(s)
            if member is None:
                await s.say_goodbye("Thank you for calling. Goodbye!")
                return
            s.member = member
            s.apply_preferences()
            if not member.info_mode:
                s.mode = app.config.get("default_mode") or app.settings.default_mode
            await s.refresh_mail_count()
            log.info("sign-on", extra={"sid": s.sid, "member": member.member_id, "ip": ip})
            await confirmation(s)
            await navigator.run(s, Highlights())
            await s.say_goodbye(f"Thank you for using {app.settings.service_name}, {member.display_name}. Goodbye!")
        except Disconnect as e:
            reason = str(e) or "disconnect"
        except (ConnectionError, OSError):
            reason = "connection lost"
        except Exception:
            reason = "error"
            log.exception("session crashed", extra={"sid": s.sid})
            with contextlib.suppress(Exception):
                await s.say_goodbye("We're sorry - the service had a problem. Please call again.")
        finally:
            if s.kicked and reason != "signed off":
                await s.say_goodbye(s.kicked)
            app.hub.remove(s.sid)
            self.per_ip[ip] -= 1
            if self.per_ip[ip] <= 0:
                del self.per_ip[ip]
            await s.close()
            log.info("disconnect", extra={"sid": s.sid, "member": s.member.member_id if s.member else "",
                                          "reason": reason, "seconds": round(time.monotonic() - started)})

    def _spawn(self, coro) -> None:
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    # -- Telnet ---------------------------------------------------------------------------------------
    async def _telnet_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        sock = writer.get_extra_info("socket")
        if sock is not None:
            with contextlib.suppress(OSError):
                import socket

                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        term = TelnetTerminal(reader, writer)
        try:
            await term.negotiate()
        except (OSError, asyncio.IncompleteReadError):
            term.closed = True
        if term.closed:  # hung up during negotiation (e.g. a health-check probe): not a session
            await term.close()
            return
        await self.handle(term)

    async def start_telnet(self) -> None:
        st = self.app.settings
        srv = await asyncio.start_server(lambda r, w: self._spawn(self._telnet_client(r, w)), st.bind_host,
                                         st.telnet_port, limit=4096)
        self._servers.append(srv)
        log.info("telnet listening", extra={"port": st.telnet_port})

    # -- SSH ------------------------------------------------------------------------------------------
    def host_key(self) -> asyncssh.SSHKey:
        path = Path(self.app.settings.data_dir) / "ssh_host_ed25519_key"
        if path.exists():
            return asyncssh.read_private_key(str(path))
        key = asyncssh.generate_private_key("ssh-ed25519")
        path.parent.mkdir(parents=True, exist_ok=True)
        key.write_private_key(str(path))
        path.chmod(0o600)
        log.warning("generated a new SSH host key", extra={"path": str(path),
                                                           "fingerprint": key.get_fingerprint()})
        return key

    async def start_ssh(self) -> None:
        st = self.app.settings
        outer = self

        class _Session(asyncssh.SSHServerSession):
            def __init__(self) -> None:
                self.term: QueueTerminal | None = None
                self.chan = None

            def connection_made(self, chan) -> None:
                self.chan = chan
                peer = chan.get_extra_info("peername")
                self.term = QueueTerminal(peer[0] if peer else "unknown", chan.write, chan.close)
                self.term.protocol = "ssh"

            def pty_requested(self, term_type, term_size, term_modes) -> bool:
                assert self.term is not None
                self.term.term_type = term_type or ""
                if term_size:
                    self.term._resized(term_size[0], term_size[1])
                return True

            def shell_requested(self) -> bool:
                return True

            def exec_requested(self, command) -> bool:
                return False

            def session_started(self) -> None:
                assert self.term is not None
                outer._spawn(outer.handle(self.term))

            def data_received(self, data, datatype) -> None:
                if self.term:
                    self.term.feed(data if isinstance(data, bytes) else data.encode())

            def terminal_size_changed(self, width, height, pixwidth, pixheight) -> None:
                if self.term:
                    self.term._resized(width, height)

            def eof_received(self) -> bool:
                if self.term:
                    self.term.eof()
                return False

            def connection_lost(self, exc) -> None:
                if self.term:
                    self.term.eof()

        class _Server(asyncssh.SSHServer):
            def begin_auth(self, username: str) -> bool:
                # The service has its own sign-on screen (member ID + password), shown inside
                # the encrypted channel, exactly as over Telnet. No SSH-level credentials.
                return False

            def session_requested(self) -> asyncssh.SSHServerSession:
                return _Session()

        srv = await asyncssh.create_server(
            _Server, st.bind_host, st.ssh_port, server_host_keys=[self.host_key()],
            encoding=None, line_editor=False, allow_scp=False,
            agent_forwarding=False, x11_forwarding=False, keepalive_interval=60,
            server_version="ProdigyClassicRevival",
        )
        self._servers.append(srv)
        log.info("ssh listening", extra={"port": st.ssh_port})

    async def start(self) -> None:
        if self.app.settings.enable_telnet:
            await self.start_telnet()
        if self.app.settings.enable_ssh:
            await self.start_ssh()
        self._mail_task = asyncio.create_task(self._watch_mail())

    async def _watch_mail(self, every: float = 15.0) -> None:
        """Mail can arrive from another process (the browser front end), so signed-on terminal
        members are checked periodically and their NEW MAIL indicator lit when the count grows."""
        while not self.closing:
            await asyncio.sleep(every)
            for sess in list(self.app.hub.sessions.values()):
                m = sess.member
                if m is None or m.member_id == "GUEST":
                    continue
                with contextlib.suppress(Exception):
                    n = await self.app.mail.unread_count(m.id)
                    if n > sess.unread_mail:
                        sess.unread_mail = n - 1  # notify() adds the one it announces
                        sess.notify("mail")
                    else:
                        sess.unread_mail = n

    async def stop(self, grace: float = 5.0) -> None:
        self.closing = True
        if getattr(self, "_mail_task", None):
            self._mail_task.cancel()
        for srv in self._servers:
            srv.close()
        for x in list(self.app.hub.sessions.values()):
            x.kicked = "The service is going down for maintenance. Please call again soon."
            x.notify("kick")
        if self.tasks:
            _done, pending = await asyncio.wait(self.tasks, timeout=grace)
            for t in pending:
                t.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        for srv in self._servers:
            with contextlib.suppress(Exception):
                await srv.wait_closed()
