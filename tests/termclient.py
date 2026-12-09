"""A scripted Telnet client with a real terminal emulator (pyte), for end-to-end tests and
for capturing genuine screenshots of the running service."""

from __future__ import annotations

import asyncio
import time

import pyte

IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
NAWS, TTYPE, ECHO, SGA, BINARY = 31, 24, 1, 3, 0


class TermClient:
    def __init__(self, cols: int = 80, rows: int = 25, term_type: str = "xterm-256color") -> None:
        self.cols, self.rows, self.term_type = cols, rows, term_type
        self.screen = pyte.Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.raw = bytearray()
        self.negotiated: list[tuple[int, int]] = []
        self._task: asyncio.Task | None = None
        self.closed = False
        self.changed = asyncio.Event()

    async def connect(self, host: str, port: int) -> TermClient:
        self.reader, self.writer = await asyncio.open_connection(host, port)
        self._task = asyncio.create_task(self._pump())
        return self

    async def _pump(self) -> None:
        assert self.reader
        state, sb, verb = "data", bytearray(), 0
        try:
            while True:
                chunk = await self.reader.read(4096)
                if not chunk:
                    break
                out = bytearray()
                for b in chunk:
                    if state == "data":
                        if b == IAC:
                            state = "iac"
                        else:
                            out.append(b)
                    elif state == "iac":
                        if b in (DO, DONT, WILL, WONT):
                            verb, state = b, "opt"
                        elif b == SB:
                            sb, state = bytearray(), "sb"
                        elif b == IAC:
                            out.append(IAC)
                            state = "data"
                        else:
                            state = "data"
                    elif state == "opt":
                        self.negotiated.append((verb, b))
                        self._answer(verb, b)
                        state = "data"
                    elif state == "sb":
                        if b == IAC:
                            state = "sb_iac"
                        else:
                            sb.append(b)
                    elif state == "sb_iac":
                        if b == SE:
                            if sb[:2] == bytes([TTYPE, 1]):
                                self._send_raw(bytes([IAC, SB, TTYPE, 0]) + self.term_type.encode() + bytes([IAC, SE]))
                            state = "data"
                        else:
                            state = "sb"
                self.raw += out
                self.stream.feed(bytes(out))
                self.changed.set()
        finally:
            self.closed = True
            self.changed.set()

    def _send_raw(self, data: bytes) -> None:
        if self.writer and not self.writer.is_closing():
            self.writer.write(data)

    def _answer(self, verb: int, opt: int) -> None:
        if verb == DO and opt == NAWS:
            self._send_raw(bytes([IAC, WILL, NAWS, IAC, SB, NAWS, 0, self.cols, 0, self.rows, IAC, SE]))
        elif verb == DO and opt == TTYPE:
            self._send_raw(bytes([IAC, WILL, TTYPE]))
        elif verb == DO:
            self._send_raw(bytes([IAC, WILL if opt in (SGA, BINARY) else WONT, opt]))
        elif verb == WILL:
            self._send_raw(bytes([IAC, DO if opt in (ECHO, SGA, BINARY) else DONT, opt]))

    def resize(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        self.screen.resize(rows, cols)
        self._send_raw(bytes([IAC, SB, NAWS, 0, cols, 0, rows, IAC, SE]))

    async def send(self, text: str | bytes, delay: float = 0.05) -> None:
        data = text.encode() if isinstance(text, str) else text
        self._send_raw(data.replace(b"\xff", b"\xff\xff"))
        if self.writer:
            await self.writer.drain()
        await asyncio.sleep(delay)

    async def line(self, text: str) -> None:
        await self.send(text + "\r")

    def text(self) -> str:
        return "\n".join(self.screen.display)

    async def wait_for(self, needle: str, timeout: float = 10.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            t = self.text()
            if needle.lower() in t.lower():
                return t
            if self.closed:
                raise AssertionError(f"connection closed while waiting for {needle!r}. Screen:\n{t}")
            left = deadline - time.monotonic()
            if left <= 0:
                raise AssertionError(f"timed out waiting for {needle!r}. Screen:\n{t}")
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), timeout=min(left, 0.5))
            except TimeoutError:
                pass

    async def settle(self, quiet: float = 0.3, timeout: float = 5.0) -> None:
        """Wait until the screen stops changing."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), timeout=quiet)
            except TimeoutError:
                return

    async def close(self) -> None:
        if self.writer:
            self.writer.close()
            try:
                await asyncio.wait_for(self.writer.wait_closed(), 2)
            except (TimeoutError, ConnectionError, OSError):
                pass
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
