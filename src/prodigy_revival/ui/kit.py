"""Reusable interface pieces: navigation, the standard screen frame and widgets.

Visual identity (an ANSI interpretation of the 1990 service; see HISTORICAL_ACCURACY.md):

  row 0      header bar: service name, page title, date/time, blinking NEW MAIL indicator
  rows 1..   page body on a blue field (white text, yellow highlights)
  H-5..H-3   advertising panel (selectable with LOOK)
  H-2        prompt / hint line
  H-1        command bar: NEXT BACK MENU JUMP HELP PATH LOOK EXIT
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..term.canvas import (
    BLACK,
    BLUE,
    BROWN,
    CYAN,
    DARKGRAY,
    GREEN,
    LIGHTCYAN,
    LIGHTGRAY,
    LIGHTGREEN,
    MAGENTA,
    RED,
    WHITE,
    YELLOW,
    Canvas,
    wrap,
)
from ..term.keys import Key

if TYPE_CHECKING:
    from .session import Session

BODY_BG = BLUE
AD_COLORS = [(RED, YELLOW, WHITE), (MAGENTA, YELLOW, WHITE), (GREEN, YELLOW, WHITE), (CYAN, BLUE, BLACK),
             (BROWN, YELLOW, WHITE)]
COMMANDS = [("N", "NEXT"), ("B", "BACK"), ("M", "MENU"), ("J", "JUMP"), ("H", "HELP"), ("P", "PATH"),
            ("L", "LOOK"), ("E", "EXIT")]


# -- navigation --------------------------------------------------------------------------------
@dataclass
class Nav:
    kind: str  # push | back | home | jump | menu | path | logoff | look | replace | help
    screen: Screen | None = None
    word: str = ""


def push(screen: Screen) -> Nav:
    return Nav("push", screen)


def replace(screen: Screen) -> Nav:
    return Nav("replace", screen)


BACK = Nav("back")
HOME = Nav("home")
MENU = Nav("menu")
LOGOFF = Nav("logoff")


class Screen:
    """A page of the service. ``run`` loops until the member navigates elsewhere."""

    title = ""
    jump: str | None = None  # the JUMP word for this page, if it has one
    help_topic = "general"
    show_ad = True
    next_hint = ""

    async def run(self, s: Session) -> Nav:  # pragma: no cover - abstract
        raise NotImplementedError


# -- layout & frame -------------------------------------------------------------------------------
@dataclass
class Frame:
    canvas: Canvas
    top: int
    bottom: int  # exclusive
    prompt_row: int

    @property
    def rows(self) -> int:
        return self.bottom - self.top


def new_frame(s: Session, title: str, *, ad: bool = True, prompt: str = "", jump: str | None = None) -> Frame:
    H = s.layout_height
    c = Canvas(80, H)
    c.fill(0, 0, 80, H, BODY_BG)
    # header bar
    c.fill(0, 0, 80, 1, CYAN)
    c.text(1, 0, s.app.settings.service_name[:26], BLUE, CYAN)
    c.fill(28, 0, 32, 1, BLUE)
    c.center(0, title[:30], YELLOW, BLUE, x=29, w=30)
    now = s.now()
    stamp = now.strftime("%a %b %d %Y").upper() if s.mode == "historical" else now.strftime("%a %b %d %I:%M%p").upper()
    if s.unread_mail and s.member and not s.is_guest:
        c.text(69, 0, " NEW MAIL ", YELLOW, RED, blink=True)
        short = now.strftime("%I:%M%p") if s.mode != "historical" else now.strftime("%Y")
        c.text(68 - len(short), 0, short, BLACK, CYAN)
    else:
        c.text(79 - len(stamp), 0, stamp, BLACK, CYAN)
    if s.mode == "historical":
        c.fill(0, 1, 80, 1, LIGHTGRAY, BLACK)
        c.text(1, 1, f"HISTORICAL MODE - simulated date {now.strftime('%B %d, %Y')}. Archival-style and fictional content.",
               BLACK, LIGHTGRAY)
    # bottom chrome
    c.fill(0, H - 1, 80, 1, LIGHTGRAY, BLACK)
    x = 1
    for _key, word in COMMANDS:
        c.text(x, H - 1, word[0], RED, LIGHTGRAY)
        c.text(x + 1, H - 1, word[1:], BLACK, LIGHTGRAY)
        x += 10
    c.text(0, H - 2, (" " + prompt)[:62].ljust(62), YELLOW, BODY_BG)
    if jump:
        tag = f"JUMP: {jump}"
        c.text(79 - len(tag), H - 2, tag, LIGHTCYAN, BODY_BG)
    top = 2 if s.mode == "historical" else 1
    bottom = H - 2
    if ad and s.ad is not None:
        bottom = H - 5
        _draw_ad(s, c, H - 5)
    return Frame(c, top, bottom, H - 2)


# Original 7x3 block pictures for the ad band, one per advertising category.
AD_ART: dict[str, tuple[tuple[str, str, str], int, int]] = {
    "computers": ((" ▄▄▄▄▄ ", " █▒▒▒█ ", " ▀▀█▀▀ "), LIGHTGRAY, BLACK),
    "modems": (("  ▄▄▄  ", " █···█ ", " ▀▀▀▀▀ "), LIGHTGRAY, BLACK),
    "software": ((" ▄▄ ▄▄ ", " █▒ █▒ ", " ▀▀ ▀▀ "), LIGHTCYAN, BLACK),
    "electronics": ((" ▄▄▄▄▄ ", " █ ◘ █ ", " ▀▀▀▀▀ "), LIGHTGRAY, BLACK),
    "entertainment": (("  ▄█▄  ", " ▐███▌ ", "  ▀ ▀  "), YELLOW, BLACK),
    "finance": ((" ▄▄▄▄▄ ", " █ $ █ ", " ▀▀▀▀▀ "), LIGHTGREEN, BLACK),
    "house": (("  ▄█▄  ", " ▐█▀█▌ ", " ▐█▄█▌ "), WHITE, BLACK),
    "mailorder": ((" ▄▄▄▄▄ ", " █▀▄▀█ ", " ▀▀▀▀▀ "), WHITE, BLACK),
    "travel": (("   ▲   ", " ◄═╬═► ", "   ▀   "), WHITE, BLACK),
}


def _draw_ad(s: Session, c: Canvas, y: int) -> None:
    ad = s.ad
    assert ad is not None
    bg, hi, fg = AD_COLORS[ad.id % len(AD_COLORS)]
    c.fill(0, y, 80, 3, bg, fg)
    x = 2
    art = AD_ART.get(getattr(ad, "category", "") or "")
    if art is not None:
        rows, afg, abg = art
        for i, row in enumerate(rows):
            c.text(1, y + i, row, afg, abg)
        x = 10
    c.text(x, y, ad.headline[: 68 - x], hi, bg)
    c.text(x, y + 1, ad.tagline[: 68 - x], fg, bg)
    c.text(x, y + 2, f"ADVERTISEMENT - {ad.advertiser}"[: 60 - x], fg if bg != CYAN else BLUE, bg)
    c.text(70, y + 1, " L=LOOK ", BLACK, LIGHTGRAY)


def heading(f: Frame, y: int, text: str, *, x: int = 2, color: int = YELLOW) -> None:
    f.canvas.text(x, f.top + y, text, color, BODY_BG)


def note(f: Frame, text: str, *, warn: bool = False) -> None:
    f.canvas.text(0, f.prompt_row, (" " + text)[:62].ljust(62), WHITE if not warn else YELLOW,
                  RED if warn else BODY_BG)


# -- global command keys ------------------------------------------------------------------------
def command_for(k: Key | None, *, allow_letters: bool = True) -> Nav | None:
    """Map the command-bar keys (and their function-key equivalents) to navigation."""
    if k is None:
        return None
    if k.name == "esc":
        return BACK
    if k.name == "home":
        return HOME
    if k.name == "f1":
        return Nav("help")
    if k.name == "f6":
        return Nav("jump")
    if not (allow_letters and k.is_char):
        return None
    c = k.char.lower()
    return {"b": BACK, "m": MENU, "j": Nav("jump"), "h": Nav("help"), "?": Nav("help"), "p": Nav("path"),
            "l": Nav("look"), "e": LOGOFF, "x": LOGOFF}.get(c)


# -- widgets --------------------------------------------------------------------------------------
@dataclass
class MenuItem:
    label: str
    value: Any = None
    detail: str = ""
    color: int = WHITE
    enabled: bool = True


@dataclass
class MenuState:
    index: int = 0
    page: int = 0
    typed: str = ""
    message: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def draw_menu(f: Frame, items: Sequence[MenuItem], st: MenuState, *, y: int = 1, x: int = 4, width: int = 72,
              per_page: int | None = None, numbered: bool = True, two_col: bool = False) -> int:
    """Draw a numbered menu into the frame body. Returns items per page."""
    rows = f.rows - y - 1
    per_page = per_page or max(1, rows * (2 if two_col else 1))
    pages = max(1, (len(items) + per_page - 1) // per_page)
    st.page = max(0, min(st.page, pages - 1))
    start = st.page * per_page
    shown = items[start:start + per_page]
    colw = width // 2 if two_col else width
    for i, it in enumerate(shown):
        idx = start + i
        col, row = (i // rows, i % rows) if two_col else (0, i)
        xx = x + col * colw
        yy = f.top + y + row
        sel = idx == st.index
        num = f"{idx + 1:>2}" if numbered else ""
        label = f"{num}  {it.label}" if numbered else it.label
        fg = it.color if it.enabled else DARKGRAY
        if sel:
            f.canvas.text(xx - 1, yy, (" " + label)[: colw - 1].ljust(colw - 1), BLUE, YELLOW)
        else:
            f.canvas.text(xx, yy, label[: colw - 2], fg, BODY_BG)
            if numbered:
                f.canvas.text(xx, yy, num, YELLOW, BODY_BG)
        if it.detail and not two_col:
            d = it.detail[: max(0, width - len(label) - 4)]
            f.canvas.text(xx + width - len(d) - 1, yy, d, LIGHTCYAN if not sel else BLUE, BODY_BG if not sel else YELLOW)
    if pages > 1:
        f.canvas.text(x + width - 16, f.top + f.rows - 1, f"PAGE {st.page + 1} OF {pages}".rjust(15), LIGHTCYAN, BODY_BG)
    if st.typed:
        f.canvas.text(0, f.prompt_row, f" Your choice: {st.typed}_  (ENTER to confirm)".ljust(62), WHITE, BODY_BG)
    return per_page


async def read_menu_key(s: Session, st: MenuState, timeout: float | None = None) -> Key | None:
    """Read a key for a menu. A pending number is committed after a short pause."""
    k = await s.read_key(1.2 if st.typed else timeout)
    if k is None and st.typed:
        return Key("enter")
    return k


def menu_key(k: Key, items: Sequence[MenuItem], st: MenuState, per_page: int) -> MenuItem | str | None:
    """Apply a key to menu state. Returns the chosen item, 'moved', or None if unhandled."""
    n = len(items)
    if n == 0:
        return None
    if k.name == "up":
        st.index = (st.index - 1) % n
    elif k.name == "down" or k.name == "tab":
        st.index = (st.index + 1) % n
    elif k.name == "pgdn" or (k.is_char and k.char in " nN" and not st.typed):
        if (st.page + 1) * per_page < n:
            st.page += 1
            st.index = st.page * per_page
        else:
            st.message = "This is the last page."
    elif k.name == "pgup" or (k.is_char and k.char in "-uU" and not st.typed):
        if st.page > 0:
            st.page -= 1
            st.index = st.page * per_page
    elif k.is_char and k.char.isdigit():
        st.typed += k.char
        v = int(st.typed)
        if v * 10 > n or len(st.typed) >= len(str(n)):  # no longer number could follow
            st.typed = ""
            if 1 <= v <= n:
                st.index = v - 1
                return items[v - 1] if items[v - 1].enabled else None
            st.message = f"Please choose 1 to {n}."
        else:
            if 1 <= v <= n:
                st.index = v - 1
        st.page = st.index // per_page
        return "moved"
    elif k.name == "enter":
        if st.typed:
            v = int(st.typed)
            st.typed = ""
            if 1 <= v <= n:
                st.index = v - 1
            else:
                st.message = f"Please choose 1 to {n}."
                return "moved"
        it = items[st.index]
        if not it.enabled:
            st.message = "That choice is not available."
            return "moved"
        return it
    elif k.name == "backspace" and st.typed:
        st.typed = st.typed[:-1]
    else:
        return None
    st.page = st.index // per_page
    return "moved"


async def input_line(s: Session, draw: Callable[[], Frame], x: int, y: int, width: int, *, initial: str = "",
                     mask: bool = False, maxlen: int | None = None, upper: bool = False,
                     allowed: Callable[[str], bool] | None = None, timeout_redraw: float | None = None) -> str | None:
    """Edit a single line at (x, y) on the frame produced by ``draw``. Enter -> text, Esc -> None."""
    buf = list(initial)
    maxlen = maxlen or width
    if s.plain:
        f = draw()
        await s.present(f.canvas)
        s.raw("> " + ("" if mask else initial))
    while True:
        if not s.plain:
            f = draw()
            text = "".join(buf)
            shown = ("*" * len(text)) if mask else text
            off = max(0, len(shown) - width + 1)
            f.canvas.text(x, y, shown[off:].ljust(width)[:width], BLACK, LIGHTGRAY)
            f.canvas.cursor = (x + min(len(shown) - off, width - 1), y)
            await s.present(f.canvas)
        k = await s.read_key(timeout_redraw)
        if k is None or k.name in ("notify", "resize"):
            if s.plain and k is not None and k.name == "resize":
                s.renderer.invalidate()
            continue
        if k.name == "enter":
            if s.plain:
                s.raw("\r\n")
                s.renderer.invalidate()
            return "".join(buf)
        if k.name in ("esc", "interrupt"):
            if s.plain:
                s.raw("\r\n")
                s.renderer.invalidate()
            return None
        if k.name == "backspace":
            if buf:
                buf.pop()
                if s.plain:
                    s.raw("\b \b")
        elif k.name == "kill":
            if s.plain:
                s.raw("\b \b" * len(buf))
            buf.clear()
        elif k.is_char and len(buf) < maxlen:
            ch = k.char.upper() if upper else k.char
            if allowed is None or allowed(ch):
                buf.append(ch)
                if s.plain:
                    s.raw("*" if mask else ch)


async def message_box(s: Session, title: str, text: str, *, base: Frame | None = None, error: bool = False,
                      wait: bool = True) -> Key | None:
    """A centered dialog. Returns the key pressed to dismiss it."""
    f = base or new_frame(s, title, ad=False)
    lines = wrap(text, 56)[:12]
    h = len(lines) + 4
    y0 = max(1, (s.layout_height - h) // 2)
    bg, fg = (RED, WHITE) if error else (LIGHTGRAY, BLACK)
    f.canvas.box(10, y0, 60, h, fg, bg, double=True, title=title[:40])
    for i, ln in enumerate(lines):
        f.canvas.text(12, y0 + 1 + i, ln, fg, bg)
    f.canvas.center(y0 + h - 2, "Press any key to continue", YELLOW if error else BLUE, bg, x=10, w=60)
    await s.present(f.canvas)
    if not wait:
        return None
    while True:
        k = await s.read_key()
        if k is not None and k.name not in ("notify", "resize"):
            return k


async def confirm(s: Session, title: str, question: str, base: Frame | None = None) -> bool:
    f = base or new_frame(s, title, ad=False)
    lines = wrap(question, 56)[:8]
    h = len(lines) + 4
    y0 = max(1, (s.layout_height - h) // 2)
    f.canvas.box(10, y0, 60, h, BLACK, LIGHTGRAY, double=True, title=title[:40])
    for i, ln in enumerate(lines):
        f.canvas.text(12, y0 + 1 + i, ln, BLACK, LIGHTGRAY)
    f.canvas.center(y0 + h - 2, "Y = Yes     N = No", BLUE, LIGHTGRAY, x=10, w=60)
    await s.present(f.canvas)
    while True:
        k = await s.read_key()
        if k is None or k.name in ("notify", "resize"):
            continue
        if k.is_char and k.char.lower() == "y":
            return True
        if (k.is_char and k.char.lower() == "n") or k.name == "esc":
            return False


async def pager(s: Session, title: str, lines: list[tuple[str, int]], *, jump: str | None = None, ad: bool = True,
                header: Callable[[Frame], int] | None = None, extra_keys: dict[str, str] | None = None,
                prompt: str = "") -> Nav | str:
    """Show colored lines a page at a time. Returns a Nav, or the extra key pressed."""
    page = 0
    message = ""
    while True:
        f = new_frame(s, title, ad=ad, jump=jump)
        start_y = header(f) if header else 0
        per = max(1, f.rows - start_y - 1)
        pages = max(1, (len(lines) + per - 1) // per)
        page = max(0, min(page, pages - 1))
        for i, (text, color) in enumerate(lines[page * per:(page + 1) * per]):
            f.canvas.text(2, f.top + start_y + i, text[:76], color, BODY_BG)
        if pages > 1:
            f.canvas.text(62, f.top + f.rows - 1, f"PAGE {page + 1} OF {pages}".rjust(16), LIGHTCYAN, BODY_BG)
        hint = prompt or ("N=next page  U=previous page" if pages > 1 else "B=back  M=menu  J=jump")
        note(f, message or hint, warn=bool(message))
        message = ""
        await s.present(f.canvas)
        k = await s.read_key(60)
        if k is None or k.name in ("notify", "resize"):
            continue
        if k.name == "pgdn" or k.name == "down" or (k.is_char and k.char in "nN "):
            if page + 1 < pages:
                page += 1
            else:
                message = "This is the last page. Press B to go back."
            continue
        if k.name in ("pgup", "up") or (k.is_char and k.char in "uU-"):
            page = max(0, page - 1)
            continue
        if extra_keys and k.name in extra_keys:
            return extra_keys[k.name]
        if extra_keys and k.is_char and k.char.lower() in extra_keys:
            return extra_keys[k.char.lower()]
        nav = command_for(k)
        if nav is not None:
            return nav
        if k.name == "enter":
            if page + 1 < pages:
                page += 1
            continue


async def edit_text(s: Session, title: str, *, initial: str = "", header_lines: Sequence[str] = (),
                    max_chars: int = 8000) -> tuple[str, str]:
    """Full-screen message editor. Returns (action, text) where action is send|draft|abort."""
    width = 76
    lines = initial.split("\n") if initial else [""]
    row, col = len(lines) - 1, len(lines[-1])
    top_line = 0
    message = "Type your message. Press ESC (or Ctrl-Z) when finished."
    if s.plain:
        return await _edit_plain(s, title, initial, header_lines, max_chars)
    while True:
        f = new_frame(s, title, ad=False)
        y = f.top
        for hl in header_lines:
            f.canvas.text(1, y, hl[:78], LIGHTCYAN, BODY_BG)
            y += 1
        f.canvas.hline(0, y, 80, YELLOW, BODY_BG)
        y += 1
        visible = f.bottom - y
        if row < top_line:
            top_line = row
        if row >= top_line + visible:
            top_line = row - visible + 1
        for i, ln in enumerate(lines[top_line:top_line + visible]):
            f.canvas.text(2, y + i, ln, WHITE, BODY_BG)
        total = sum(len(x) + 1 for x in lines)
        note(f, f"{message}  [{total}/{max_chars}]")
        f.canvas.cursor = (2 + col, y + row - top_line)
        await s.present(f.canvas)
        k = await s.read_key()
        if k is None or k.name in ("notify", "resize"):
            continue
        message = "ESC = finish   Arrows move   Ctrl-U clears line"
        if k.name in ("esc", "interrupt") or (k.is_char and k.char == "\x1a"):
            choice = await _finish_menu(s)
            text = "\n".join(lines).rstrip()
            if choice == "c":
                continue
            return {"s": "send", "d": "draft", "a": "abort"}[choice], text
        if k.name == "up":
            row = max(0, row - 1)
            col = min(col, len(lines[row]))
        elif k.name == "down":
            row = min(len(lines) - 1, row + 1)
            col = min(col, len(lines[row]))
        elif k.name == "left":
            if col > 0:
                col -= 1
            elif row > 0:
                row -= 1
                col = len(lines[row])
        elif k.name == "right":
            if col < len(lines[row]):
                col += 1
            elif row < len(lines) - 1:
                row, col = row + 1, 0
        elif k.name == "home":
            col = 0
        elif k.name == "end":
            col = len(lines[row])
        elif k.name == "enter":
            if total >= max_chars or len(lines) >= 400:
                message = "The message is as long as it can be."
                continue
            lines[row], rest = lines[row][:col], lines[row][col:]
            lines.insert(row + 1, rest)
            row, col = row + 1, 0
        elif k.name == "backspace":
            if col > 0:
                lines[row] = lines[row][:col - 1] + lines[row][col:]
                col -= 1
            elif row > 0:
                col = len(lines[row - 1])
                lines[row - 1] += lines.pop(row)
                row -= 1
        elif k.name == "delete":
            if col < len(lines[row]):
                lines[row] = lines[row][:col] + lines[row][col + 1:]
            elif row < len(lines) - 1:
                lines[row] += lines.pop(row + 1)
        elif k.name == "kill":
            lines[row], col = "", 0
        elif k.is_char:
            if total >= max_chars:
                message = "The message is as long as it can be."
                continue
            lines[row] = lines[row][:col] + k.char + lines[row][col:]
            col += 1
            if len(lines[row]) > width:  # word wrap
                original = lines[row]
                cut = original.rfind(" ", 0, width)
                cut = cut if cut > 0 else width
                head, tail = original[:cut], original[cut:].lstrip()
                lines[row] = head
                lines.insert(row + 1, tail)
                if col > len(head):
                    col = max(0, min(len(tail), col - (len(original) - len(tail))))
                    row += 1


async def _finish_menu(s: Session) -> str:
    f = new_frame(s, "MESSAGE OPTIONS", ad=False)
    f.canvas.box(20, 7, 40, 8, BLACK, LIGHTGRAY, double=True, title="FINISHED?")
    for i, t in enumerate(["S = Send / post it", "D = Save as a draft", "C = Continue editing", "A = Abandon it"]):
        f.canvas.text(24, 9 + i, t, BLACK, LIGHTGRAY)
    await s.present(f.canvas)
    while True:
        k = await s.read_key()
        if k is not None and k.is_char and k.char.lower() in "sdca":
            return k.char.lower()
        if k is not None and k.name == "esc":
            return "c"


async def _edit_plain(s: Session, title: str, initial: str, header_lines: Sequence[str], max_chars: int) -> tuple[str, str]:
    s.raw(f"\r\n{title}\r\n" + "".join(h + "\r\n" for h in header_lines))
    s.raw("Enter your message. Type a period (.) alone on a line to finish.\r\n")
    lines = initial.split("\n") if initial else []
    for ln in lines:
        s.raw(ln + "\r\n")
    while sum(len(x) + 1 for x in lines) < max_chars:
        ln = await input_line(s, lambda: new_frame(s, title, ad=False), 0, 0, 76)
        if ln is None or ln == ".":
            break
        lines.append(ln)
    s.raw("S)end, D)raft or A)bandon? ")
    while True:
        k = await s.read_key()
        if k is not None and k.is_char and k.char.lower() in "sda":
            s.raw(k.char + "\r\n")
            s.renderer.invalidate()
            return {"s": "send", "d": "draft", "a": "abort"}[k.char.lower()], "\n".join(lines).rstrip()


Handler = Callable[["Session"], Awaitable[Nav]]
