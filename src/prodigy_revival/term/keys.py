"""Keyboard input decoding.

Terminals send a mix of printable characters, control codes and escape sequences
(VT100, xterm, SCO/ANSI-BBS and Linux-console flavours). :class:`KeyParser` turns that
byte stream into :class:`Key` events. A lone ESC is ambiguous (it also starts every
sequence), so the session flushes a pending ESC after a short timeout.
"""

from __future__ import annotations

import codecs
from dataclasses import dataclass

# Final parts of CSI / SS3 sequences
_CSI = {
    "A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end", "K": "end",
    "1~": "home", "2~": "insert", "3~": "delete", "4~": "end", "5~": "pgup", "6~": "pgdn",
    "7~": "home", "8~": "end", "11~": "f1", "12~": "f2", "13~": "f3", "14~": "f4", "15~": "f5",
    "17~": "f6", "18~": "f7", "19~": "f8", "20~": "f9", "21~": "f10", "[A": "f1", "[B": "f2",
    "M": "f1", "N": "f2", "P": "f1", "Q": "f2", "R": "f3", "S": "f4", "Z": "backtab",
    "U": "pgdn", "V": "pgup",
}  # fmt: skip
_SS3 = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end",
        "P": "f1", "Q": "f2", "R": "f3", "S": "f4", "M": "enter"}


@dataclass(frozen=True, slots=True)
class Key:
    name: str  # "char", "enter", "esc", "up", ...
    char: str = ""

    @property
    def is_char(self) -> bool:
        return self.name == "char"

    def __str__(self) -> str:
        return self.char if self.is_char else f"<{self.name}>"


ENTER = Key("enter")
ESC = Key("esc")


class KeyParser:
    def __init__(self, charset: str = "utf-8") -> None:
        self.set_charset(charset)
        self._buf = ""
        self._last_cr = False

    def set_charset(self, charset: str) -> None:
        self.charset = charset
        enc = "cp437" if charset == "cp437" else ("utf-8" if charset == "utf-8" else "latin-1")
        self._decoder = codecs.getincrementaldecoder(enc)("replace")

    @property
    def pending_escape(self) -> bool:
        return self._buf.startswith("\x1b")

    def feed(self, data: bytes) -> list[Key]:
        self._buf += self._decoder.decode(data)
        return self._drain(final=False)

    def flush(self) -> list[Key]:
        """Called after an ESC timeout: whatever is buffered is taken literally."""
        return self._drain(final=True)

    def _drain(self, final: bool) -> list[Key]:
        keys: list[Key] = []
        while self._buf:
            ch = self._buf[0]
            if ch == "\x1b":
                k, used = self._escape(self._buf, final)
                if k is None and used == 0:
                    break  # incomplete sequence; wait for more bytes (or the timeout)
                self._buf = self._buf[used:]
                if k:
                    keys.append(k)
                self._last_cr = False
                continue
            self._buf = self._buf[1:]
            if ch == "\r":
                self._last_cr = True
                keys.append(ENTER)
                continue
            if ch in ("\n", "\x00"):
                if self._last_cr:  # CR LF / CR NUL pairs are a single Enter
                    self._last_cr = False
                    continue
                if ch == "\n":
                    keys.append(ENTER)
                continue
            self._last_cr = False
            if ch in ("\x7f", "\x08"):
                keys.append(Key("backspace"))
            elif ch == "\t":
                keys.append(Key("tab"))
            elif ch == "\x0c":
                keys.append(Key("redraw"))  # Ctrl-L
            elif ch == "\x03" or ch == "\x04":
                keys.append(Key("interrupt"))
            elif ch == "\x15":
                keys.append(Key("kill"))  # Ctrl-U
            elif ord(ch) < 32:
                continue
            else:
                keys.append(Key("char", ch))
        return keys

    @staticmethod
    def _escape(buf: str, final: bool) -> tuple[Key | None, int]:
        if len(buf) == 1:
            return (ESC, 1) if final else (None, 0)
        second = buf[1]
        if second == "\x1b":
            return ESC, 1
        if second == "[":
            # CSI: parameters/intermediates then a final byte in @-~
            i = 2
            if i < len(buf) and buf[i] == "[":  # Linux console F1-F5: ESC [ [ A
                if i + 1 < len(buf):
                    return Key(_CSI.get(buf[2:4], "unknown")), 4
                return (ESC, 1) if final else (None, 0)
            while i < len(buf) and not ("@" <= buf[i] <= "~"):
                i += 1
            if i >= len(buf):
                return (ESC, 1) if final else (None, 0)
            body = buf[2 : i + 1]
            final_byte, params = body[-1], body[:-1]
            if final_byte == "~":
                key = _CSI.get(params.split(";")[0] + "~")
            else:
                key = _CSI.get(final_byte)
            return Key(key or "unknown"), i + 1
        if second == "O":
            if len(buf) < 3:
                return (ESC, 1) if final else (None, 0)
            return Key(_SS3.get(buf[2], "unknown")), 3
        # Alt+key or a lone ESC followed by a normal key: report ESC, keep the key.
        return ESC, 1
