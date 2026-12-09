"""Transport-independent terminal connections (Telnet and SSH)."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable

# --- Telnet protocol constants (RFC 854 and friends) ------------------------------------------
IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
NOP, GA, AYT, IP, BRK, EC, EL, DM = 241, 249, 246, 244, 243, 247, 248, 242
OPT_BINARY, OPT_ECHO, OPT_SGA, OPT_TTYPE, OPT_NAWS, OPT_LINEMODE = 0, 1, 3, 24, 31, 34
TTYPE_IS, TTYPE_SEND = 0, 1


class Terminal:
    """Base class: a bidirectional byte stream plus terminal metadata."""

    protocol = "?"

    def __init__(self, peer: str) -> None:
        self.peer = peer
        self.width = 80
        self.height = 24
        self.term_type = ""
        self.size_known = False
        self.closed = False
        self.on_resize: Callable[[int, int], None] | None = None

    async def negotiate(self) -> None:  # pragma: no cover - trivial default
        return None

    async def read(self) -> bytes:
        raise NotImplementedError

    def write(self, data: bytes) -> None:
        raise NotImplementedError

    async def drain(self) -> None:
        return None

    async def close(self) -> None:
        raise NotImplementedError

    def _resized(self, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        changed = (w, h) != (self.width, self.height)
        self.width, self.height, self.size_known = w, h, True
        if changed and self.on_resize:
            self.on_resize(w, h)


class TelnetTerminal(Terminal):
    protocol = "telnet"

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        super().__init__(f"{peer[0]}" if peer else "unknown")
        self._r = reader
        self._w = writer
        self._state = "data"  # data | iac | opt | sb | sb_iac
        self._verb = 0
        self._sb: bytearray = bytearray()
        self._pending = bytearray()  # data received while negotiating
        self._local: dict[int, bool] = {}  # options we (server) have enabled
        self._remote: dict[int, bool] = {}  # options the client has enabled
        self._asked: set[tuple[int, int]] = set()
        self._ttype_event = asyncio.Event()
        self._naws_event = asyncio.Event()
        self.interrupted = False

    # -- negotiation --------------------------------------------------------------------------
    def _send_cmd(self, verb: int, opt: int) -> None:
        if (verb, opt) in self._asked:
            return
        self._asked.add((verb, opt))
        self._w.write(bytes([IAC, verb, opt]))

    async def negotiate(self, wait: float = 1.5) -> None:
        # Character-at-a-time mode with server-side echo, 8-bit clean, window size, terminal type.
        for verb, opt in ((WILL, OPT_ECHO), (WILL, OPT_SGA), (DO, OPT_SGA), (WILL, OPT_BINARY),
                          (DO, OPT_BINARY), (DO, OPT_NAWS), (DO, OPT_TTYPE)):
            self._send_cmd(verb, opt)
        with contextlib.suppress(ConnectionError):
            await self._w.drain()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait
        while loop.time() < deadline and not (self._ttype_event.is_set() and self._naws_event.is_set()):
            try:
                chunk = await asyncio.wait_for(self._r.read(1024), timeout=max(0.01, deadline - loop.time()))
            except TimeoutError:
                break
            if not chunk:
                self.closed = True
                break
            self._pending += self._process(chunk)

    def _on_option(self, verb: int, opt: int) -> None:
        if verb == DO:
            if opt in (OPT_ECHO, OPT_SGA, OPT_BINARY):
                self._local[opt] = True
                self._send_cmd(WILL, opt)
            else:
                self._send_cmd(WONT, opt)
        elif verb == DONT:
            self._local[opt] = False
            self._send_cmd(WONT, opt)
        elif verb == WILL:
            if opt in (OPT_NAWS, OPT_TTYPE, OPT_SGA, OPT_BINARY):
                self._remote[opt] = True
                self._send_cmd(DO, opt)
                if opt == OPT_TTYPE:
                    self._w.write(bytes([IAC, SB, OPT_TTYPE, TTYPE_SEND, IAC, SE]))
            else:
                self._send_cmd(DONT, opt)
        elif verb == WONT:
            self._remote[opt] = False
            if opt == OPT_TTYPE:
                self._ttype_event.set()
            if opt == OPT_NAWS:
                self._naws_event.set()

    def _on_subneg(self, data: bytes) -> None:
        if not data:
            return
        opt = data[0]
        if opt == OPT_NAWS and len(data) >= 5:
            w = (data[1] << 8) | data[2]
            h = (data[3] << 8) | data[4]
            self._resized(w, h)
            self._naws_event.set()
        elif opt == OPT_TTYPE and len(data) >= 2 and data[1] == TTYPE_IS:
            self.term_type = data[2:].decode("ascii", "replace")[:40]
            self._ttype_event.set()

    def _process(self, chunk: bytes) -> bytes:
        out = bytearray()
        for b in chunk:
            st = self._state
            if st == "data":
                if b == IAC:
                    self._state = "iac"
                else:
                    out.append(b)
            elif st == "iac":
                if b == IAC:
                    out.append(IAC)
                    self._state = "data"
                elif b in (DO, DONT, WILL, WONT):
                    self._verb = b
                    self._state = "opt"
                elif b == SB:
                    self._sb = bytearray()
                    self._state = "sb"
                else:
                    if b in (IP, BRK):
                        self.interrupted = True
                        out.append(3)  # behave like Ctrl-C
                    elif b == AYT:
                        self._w.write(b"\r\n[Yes]\r\n")
                    self._state = "data"
            elif st == "opt":
                self._on_option(self._verb, b)
                self._state = "data"
            elif st == "sb":
                if b == IAC:
                    self._state = "sb_iac"
                elif len(self._sb) < 256:
                    self._sb.append(b)
            elif st == "sb_iac":
                if b == SE:
                    self._on_subneg(bytes(self._sb))
                    self._state = "data"
                else:
                    if b == IAC and len(self._sb) < 256:
                        self._sb.append(IAC)
                    self._state = "sb"
        return bytes(out)

    # -- I/O ------------------------------------------------------------------------------------
    async def read(self) -> bytes:
        if self._pending:
            data, self._pending = bytes(self._pending), bytearray()
            return data
        while not self.closed:
            try:
                chunk = await self._r.read(1024)
            except (ConnectionError, OSError):
                chunk = b""
            if not chunk:
                self.closed = True
                return b""
            data = self._process(chunk)
            if data:
                return data
        return b""

    def write(self, data: bytes) -> None:
        if self.closed or self._w.is_closing():
            return
        self._w.write(data.replace(b"\xff", b"\xff\xff"))

    async def drain(self) -> None:
        with contextlib.suppress(ConnectionError, OSError):
            await self._w.drain()

    async def close(self) -> None:
        self.closed = True
        with contextlib.suppress(Exception):
            self._w.close()
            await asyncio.wait_for(self._w.wait_closed(), 2)


class QueueTerminal(Terminal):
    """A terminal fed by an asyncio queue (used by the SSH server and by tests)."""

    protocol = "ssh"

    def __init__(self, peer: str, writer: Callable[[bytes], None], closer: Callable[[], None]) -> None:
        super().__init__(peer)
        self._q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=256)
        self._writer = writer
        self._closer = closer

    def feed(self, data: bytes) -> None:
        with contextlib.suppress(asyncio.QueueFull):
            self._q.put_nowait(data)

    def eof(self) -> None:
        self.closed = True
        with contextlib.suppress(asyncio.QueueFull):
            self._q.put_nowait(b"")

    async def read(self) -> bytes:
        if self.closed and self._q.empty():
            return b""
        return await self._q.get()

    def write(self, data: bytes) -> None:
        if not self.closed:
            with contextlib.suppress(Exception):
                self._writer(data)

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            with contextlib.suppress(Exception):
                self._closer()
