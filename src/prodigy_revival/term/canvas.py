"""A virtual character-cell screen.

Screens draw into a :class:`Canvas`; a :class:`~prodigy_revival.term.renderer.Renderer`
turns the difference between two canvases into the fewest ANSI sequences it can, so the
service never repaints more than what changed (important at 2400 bps and over slow links).
"""

from __future__ import annotations

from dataclasses import dataclass

# The 16 classic PC/ANSI colors. 0-7 are normal, 8-15 bright (rendered as bold+color).
BLACK, BLUE, GREEN, CYAN, RED, MAGENTA, BROWN, LIGHTGRAY = range(8)
DARKGRAY, LIGHTBLUE, LIGHTGREEN, LIGHTCYAN, LIGHTRED, LIGHTMAGENTA, YELLOW, WHITE = range(8, 16)

COLOR_NAMES = {
    "black": BLACK, "blue": BLUE, "green": GREEN, "cyan": CYAN, "red": RED, "magenta": MAGENTA,
    "brown": BROWN, "lightgray": LIGHTGRAY, "darkgray": DARKGRAY, "lightblue": LIGHTBLUE,
    "lightgreen": LIGHTGREEN, "lightcyan": LIGHTCYAN, "lightred": LIGHTRED,
    "lightmagenta": LIGHTMAGENTA, "yellow": YELLOW, "white": WHITE,
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Attr:
    fg: int = LIGHTGRAY
    bg: int = BLACK
    blink: bool = False


@dataclass(slots=True)
class Cell:
    ch: str = " "
    attr: Attr = Attr()


class Canvas:
    def __init__(self, width: int = 80, height: int = 24, attr: Attr | None = None) -> None:
        self.width = width
        self.height = height
        base = attr or Attr()
        self.cells: list[list[Cell]] = [[Cell(" ", base) for _ in range(width)] for _ in range(height)]
        self.cursor: tuple[int, int] | None = None  # visible cursor position, if any

    # -- primitives ---------------------------------------------------------------------------
    def put(self, x: int, y: int, ch: str, attr: Attr) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.cells[y][x] = Cell(ch, attr)

    def text(self, x: int, y: int, s: str, fg: int = WHITE, bg: int = BLUE, *, blink: bool = False,
             width: int | None = None) -> int:
        """Write ``s`` at (x, y). Clipped to ``width`` (and the canvas). Returns the end column."""
        attr = Attr(fg, bg, blink)
        if width is not None:
            s = s[:width].ljust(width)
        for i, ch in enumerate(s):
            if ch in "\r\n\t":
                ch = " "
            self.put(x + i, y, ch, attr)
        return x + len(s)

    def fill(self, x: int, y: int, w: int, h: int, bg: int, fg: int = WHITE, ch: str = " ") -> None:
        attr = Attr(fg, bg)
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.put(xx, yy, ch, attr)

    def hline(self, x: int, y: int, w: int, fg: int, bg: int, ch: str = "─") -> None:
        self.text(x, y, ch * w, fg, bg)

    def box(self, x: int, y: int, w: int, h: int, fg: int, bg: int, *, double: bool = False,
            title: str | None = None, fill: bool = True) -> None:
        tl, tr, bl, br, hz, vt = ("╔", "╗", "╚", "╝", "═", "║") if double else ("┌", "┐", "└", "┘", "─", "│")
        if fill:
            self.fill(x, y, w, h, bg, fg)
        self.text(x, y, tl + hz * (w - 2) + tr, fg, bg)
        for yy in range(y + 1, y + h - 1):
            self.text(x, yy, vt, fg, bg)
            self.text(x + w - 1, yy, vt, fg, bg)
        self.text(x, y + h - 1, bl + hz * (w - 2) + br, fg, bg)
        if title:
            t = f" {title} "
            self.text(x + max(1, (w - len(t)) // 2), y, t, fg, bg)

    def center(self, y: int, s: str, fg: int = WHITE, bg: int = BLUE, x: int = 0, w: int | None = None,
               *, blink: bool = False) -> None:
        w = self.width if w is None else w
        s = s[:w]
        self.text(x + (w - len(s)) // 2, y, s, fg, bg, blink=blink)

    # -- inspection (tests, screenshots, plain-text mode) -----------------------------------
    def row_text(self, y: int) -> str:
        return "".join(c.ch for c in self.cells[y])

    def plain(self) -> str:
        return "\n".join(self.row_text(y).rstrip() for y in range(self.height))

    def copy(self) -> Canvas:
        c = Canvas(self.width, self.height)
        c.cells = [[Cell(cell.ch, cell.attr) for cell in row] for row in self.cells]
        c.cursor = self.cursor
        return c


def wrap(text: str, width: int) -> list[str]:
    """Word-wrap text to ``width`` columns, preserving blank-line paragraph breaks."""
    out: list[str] = []
    for para in text.replace("\r\n", "\n").split("\n"):
        words = para.split()
        if not words:
            out.append("")
            continue
        line = ""
        for w in words:
            while len(w) > width:  # hard-break very long tokens such as URLs
                if line:
                    out.append(line)
                    line = ""
                out.append(w[:width])
                w = w[width:]
            if not line:
                line = w
            elif len(line) + 1 + len(w) <= width:
                line += " " + w
            else:
                out.append(line)
                line = w
        if line:
            out.append(line)
    return out
