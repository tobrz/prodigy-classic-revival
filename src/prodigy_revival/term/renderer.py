"""Turn canvases into bytes for a particular terminal.

Modes
-----
``ansi``   ANSI/VT100 colors + cursor positioning (SyncTERM, NetRunner, PuTTY, xterm...)
``plain``  No escape sequences at all: each screen is printed as plain text lines. For
           dumb terminals and vintage machines without ANSI support.

Charsets
--------
``cp437``  IBM PC code page 437 (BBS clients: SyncTERM, NetRunner, mTelnet...)
``utf-8``  Modern terminals (macOS Terminal, Windows Terminal, GNOME, PuTTY in UTF-8)
``ascii``  7-bit only: line-drawing characters are replaced with + - | etc.
"""

from __future__ import annotations

from .canvas import Attr, Canvas

ASCII_FALLBACK = {
    "─": "-", "━": "-", "│": "|", "┃": "|", "┌": "+", "┐": "+", "└": "+", "┘": "+", "├": "+",
    "┤": "+", "┬": "+", "┴": "+", "┼": "+", "═": "=", "║": "|", "╔": "+", "╗": "+", "╚": "+",
    "╝": "+", "╠": "+", "╣": "+", "╦": "+", "╩": "+", "╬": "+", "█": "#", "▓": "#", "▒": ":",
    "░": ".", "▀": "~", "▄": "_", "▌": "|", "▐": "|", "►": ">", "◄": "<", "▲": "^", "▼": "v",
    "•": "*", "·": ".", "♠": "S", "♥": "H", "♦": "D", "♣": "C", "°": "o", "…": "...",
    "—": "-", "–": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "■": "#", "√": "v", "←": "<",
    "→": ">", "↑": "^", "↓": "v", "☼": "*", "≈": "~", "≡": "=", "◘": "o", "±": "+/-", "é": "e", "è": "e", "ü": "u",
    "ö": "o", "ä": "a", "ñ": "n", "ç": "c", "á": "a", "í": "i", "ó": "o", "ú": "u", " ": " ",
}  # fmt: skip

CHARSETS = ("cp437", "utf-8", "ascii")


def to_ascii(s: str) -> str:
    out = []
    for ch in s:
        if ord(ch) < 128:
            out.append(ch)
        else:
            out.append(ASCII_FALLBACK.get(ch, "?"))
    return "".join(out)


def encode_text(s: str, charset: str) -> bytes:
    if charset == "utf-8":
        return s.encode("utf-8", "replace")
    if charset == "cp437":
        out = bytearray()
        for ch in s:
            try:
                out += ch.encode("cp437")
            except UnicodeEncodeError:
                out += to_ascii(ch).encode("ascii", "replace")
        return bytes(out)
    return to_ascii(s).encode("ascii", "replace")


# Canvas colors use IBM PC/CGA numbering (1 = blue, 4 = red); ANSI SGR uses 1 = red, 4 = blue.
PC_TO_ANSI = (0, 4, 2, 6, 1, 5, 3, 7)


def sgr(attr: Attr, color: bool = True) -> str:
    if not color:
        return "\x1b[0;5m" if attr.blink else "\x1b[0m"
    parts = ["0"]
    if attr.fg >= 8:
        parts.append("1")
    if attr.blink:
        parts.append("5")
    parts.append(str(30 + PC_TO_ANSI[attr.fg & 7]))
    parts.append(str(40 + PC_TO_ANSI[attr.bg & 7]))
    return "\x1b[" + ";".join(parts) + "m"


class Renderer:
    """Keeps the last frame sent to one terminal and emits only the differences."""

    def __init__(self, width: int = 80, height: int = 24, charset: str = "utf-8", mode: str = "ansi",
                 color: bool = True) -> None:
        self.width = width
        self.height = height
        self.charset = charset
        self.mode = mode
        self.color = color
        self._last: Canvas | None = None

    def invalidate(self) -> None:
        self._last = None

    def render(self, canvas: Canvas) -> bytes:
        if self.mode == "plain":
            return self._render_plain(canvas)
        out: list[str] = []
        prev = self._last
        if prev is None or prev.width != canvas.width or prev.height != canvas.height:
            out.append("\x1b[?7l")  # no autowrap: writing column 80 must never scroll
            out.append(sgr(canvas.cells[0][0].attr, self.color) + "\x1b[2J")
            prev = None
        cur_attr: Attr | None = None
        for y in range(canvas.height):
            row = canvas.cells[y]
            last_col = canvas.width - 1 if y == canvas.height - 1 else canvas.width
            for start, end in self._runs(row, prev.cells[y] if prev else None, last_col):
                out.append(f"\x1b[{y + 1};{start + 1}H")
                for xx in range(start, end):
                    cell = row[xx]
                    if cell.attr != cur_attr:
                        out.append(sgr(cell.attr, self.color))
                        cur_attr = cell.attr
                    out.append(cell.ch)
        if canvas.cursor is not None:
            cx, cy = canvas.cursor
            out.append(f"\x1b[{cy + 1};{cx + 1}H\x1b[?25h")
        else:
            out.append(f"\x1b[{canvas.height};{canvas.width}H\x1b[?25l")
        self._last = canvas.copy()
        return encode_text("".join(out), self.charset)

    @staticmethod
    def _runs(row, prow, limit: int) -> list[tuple[int, int]]:
        """Column ranges [start, end) that changed; gaps of <5 unchanged cells are bridged."""
        if prow is None:
            return [(0, limit)]
        changed = [i for i in range(limit) if row[i].ch != prow[i].ch or row[i].attr != prow[i].attr]
        runs: list[tuple[int, int]] = []
        for i in changed:
            if runs and i - runs[-1][1] < 5:
                runs[-1] = (runs[-1][0], i + 1)
            else:
                runs.append((i, i + 1))
        return runs

    def _render_plain(self, canvas: Canvas) -> bytes:
        text = canvas.plain()
        if self._last is not None and self._last.plain() == text:
            return b""
        self._last = canvas.copy()
        lines = [ln for ln in text.split("\n")]
        while lines and not lines[-1].strip():
            lines.pop()
        return encode_text("\r\n" + "\r\n".join(lines) + "\r\n", self.charset)
