"""Opening screen, sign-on, new-member registration and connection confirmation."""

from __future__ import annotations

import asyncio

from ...db.models import Member
from ...services.accounts import GUEST_ID, display_name_problem, normalize_id
from ...services.security import password_problem
from ...term.canvas import (
    BLACK,
    BLUE,
    CYAN,
    LIGHTCYAN,
    LIGHTGRAY,
    LIGHTGREEN,
    RED,
    WHITE,
    YELLOW,
    Canvas,
)
from ..kit import Frame, input_line, message_box
from ..session import Disconnect, Session


def opening(s: Session, status: str = "", warn: bool = False) -> Frame:
    """The sign-on screen (original artwork in the spirit of the 1990 service)."""
    H = s.layout_height
    c = Canvas(80, H)
    c.fill(0, 0, 80, H, BLUE)
    # night sky with a fixed scatter of stars, then the horizon (original period-style backdrop)
    c.fill(0, 0, 80, 4, BLACK)
    seed = 7
    for _ in range(34):
        seed = (seed * 9301 + 49297) % 233280
        x = seed % 80
        seed = (seed * 9301 + 49297) % 233280
        c.text(x, seed % 4, "*" if seed % 5 == 0 else ".", WHITE if seed % 3 else LIGHTGRAY, BLACK)
    c.fill(0, 4, 80, 1, BLUE, CYAN, "▄")
    name = s.app.settings.service_name
    c.center(1, f" {' '.join(name.upper()) if len(name) <= 34 else name.upper()} ", YELLOW, BLUE)
    c.center(2, f" {s.app.settings.service_description[:70]} ", WHITE, BLACK)
    c.center(6, "Live news - weather - sports - markets - mail - boards - games", LIGHTCYAN, BLUE)
    # original emblem: a period terminal with a lit screen
    for i, (row, fg) in enumerate(((" ▄▄▄▄▄▄▄▄ ", LIGHTGRAY), (" █      █ ", LIGHTGRAY), (" █      █ ", LIGHTGRAY),
                                   (" ▀▀▀██▀▀▀ ", LIGHTGRAY), ("  ▀▀▀▀▀▀  ", LIGHTGRAY))):
        c.text(5, 9 + i, row, fg, BLUE)
    c.text(7, 10, "≡≡≡≡", YELLOW, BLUE)
    c.text(7, 11, "──  ", LIGHTCYAN, BLUE)
    # sign-on box with a drop shadow
    c.fill(19, 11, 46, 7, BLACK)
    c.box(18, 10, 46, 7, BLACK, LIGHTGRAY, title="SIGN ON")
    c.text(21, 12, "Member ID :", BLUE, LIGHTGRAY)
    c.text(21, 14, "Password  :", BLUE, LIGHTGRAY)
    c.text(33, 12, " " * 14, BLACK, YELLOW)
    c.text(33, 14, " " * 14, BLACK, WHITE)
    tips = []
    if s.app.settings.enable_registration:
        tips.append("NEW = become a member")
    if guest_enabled(s):
        tips.append("GUEST = look around")
    tips.append("Q = quit")
    c.center(18, "   ".join(tips), WHITE, BLUE)
    if s.term.protocol == "telnet":
        c.center(19, "Telnet is NOT encrypted - use the SSH port to protect your password.", YELLOW, BLUE)
    else:
        c.center(19, "Connected securely over SSH.", LIGHTGREEN, BLUE)
    c.center(H - 3, "An independent community recreation. Not affiliated with or endorsed by Prodigy",
             LIGHTGRAY, BLUE)
    c.center(H - 2, "Services Co. or its successors. All content and artwork are original.", LIGHTGRAY, BLUE)
    if status:
        c.center(H - 5, f" {status} "[:78], WHITE if warn else YELLOW, RED if warn else BLUE)
    c.fill(0, H - 1, 80, 1, LIGHTGRAY)
    c.text(1, H - 1, f"Connected via {s.term.protocol.upper()}  -  {s.app.settings.service_name}"[:60], BLACK, LIGHTGRAY)
    return Frame(c, 1, H - 2, H - 2)


def guest_enabled(s: Session) -> bool:
    v = s.app.config.get("guest_access")
    return s.app.settings.enable_guest_access if v == "" else v == "on"


def guest_member() -> Member:
    return Member(id=0, member_id=GUEST_ID, display_name="Guest", role="member", status="active",
                  path_words=[], watchlist=[], saved_locations=[], session_count=0, term_charset="auto",
                  term_mode="ansi", term_color=True, info_mode="", blackjack_chips=500, location_query="")


async def sign_on(s: Session) -> Member | None:
    """Returns the signed-on member (or a guest), or None if the caller hung up / quit."""
    app = s.app
    status = ""
    warn = False
    attempts = 0
    while True:
        def draw_id(st=status, w=warn) -> Frame:
            return opening(s, st, w)

        raw = await input_line(s, draw_id, 32, 12, 14, upper=True, maxlen=12,
                               allowed=lambda ch: ch.isalnum())
        if raw is None:
            continue
        mid = normalize_id(raw)
        if mid in ("Q", "QUIT", "BYE"):
            return None
        if mid == "NEW":
            m = await register(s)
            if m is not None:
                return m
            status, warn = "", False
            continue
        if mid == GUEST_ID:
            if guest_enabled(s):
                return guest_member()
            status, warn = "Guest access is not available on this service.", True
            continue
        if not mid:
            continue

        def draw_pw(st=status, w=warn, shown=mid) -> Frame:
            f = opening(s, st, w)
            f.canvas.text(32, 12, shown.ljust(14), BLACK, WHITE)
            return f

        pw = await input_line(s, draw_pw, 32, 14, 14, mask=True, maxlen=72)
        if pw is None:
            continue
        ip = s.term.peer
        if app.login_limiter.count(ip) >= app.login_limiter.limit:  # only failures are counted
            status, warn = "Too many sign-on attempts from your connection. Please wait and try later.", True
            await asyncio.sleep(2)
            attempts += 1
            if attempts > 3:
                raise Disconnect("rate-limited")
            continue

        def draw_wait(shown=mid) -> Frame:
            f = opening(s, "Checking your ID and password...")
            f.canvas.text(32, 12, shown.ljust(14), BLACK, WHITE)
            f.canvas.text(32, 14, "*" * 8 + " " * 6, BLACK, WHITE)
            return f

        await s.present(draw_wait().canvas)
        res = await app.accounts.authenticate(mid, pw, ip=ip, protocol=s.term.protocol)
        if res.member is None:
            app.login_limiter.allow(ip)  # record the failure against this address
            attempts += 1
            status, warn = res.message, True
            await asyncio.sleep(min(3, attempts))  # slow down guessing
            if attempts >= 5:
                await s.present(opening(s, "Too many unsuccessful attempts. Goodbye.", True).canvas)
                raise Disconnect("too many failures")
            continue
        m = res.member
        if m.must_change_password:
            if not await forced_password_change(s, m):
                return None
        return m


async def forced_password_change(s: Session, m: Member) -> bool:
    msg = "Your password was reset by the system operator. Please choose a new password."
    while True:
        await message_box(s, "NEW PASSWORD REQUIRED", msg)
        pw1 = await _ask(s, "NEW PASSWORD", "Choose a new password (8 or more characters):", mask=True)
        if pw1 is None:
            return False
        pw2 = await _ask(s, "NEW PASSWORD", "Type the new password again:", mask=True)
        if pw2 is None:
            return False
        if pw1 != pw2:
            msg = "The two passwords did not match. Please try again."
            continue
        err = await s.app.accounts.change_password(m.id, None, pw1)
        if err:
            msg = err
            continue
        m.must_change_password = False
        return True


def _form(s: Session, title: str, lines: list[str], prompt: str) -> Frame:
    H = s.layout_height
    c = Canvas(80, H)
    c.fill(0, 0, 80, H, BLUE)
    c.fill(0, 0, 80, 1, CYAN)
    c.text(1, 0, s.app.settings.service_name[:40], WHITE, CYAN)
    c.center(2, title, YELLOW, BLUE)
    c.hline(10, 3, 60, LIGHTCYAN, BLUE, "═")
    for i, ln in enumerate(lines):
        c.text(6, 5 + i, ln[:70], WHITE, BLUE)
    c.box(6, 14, 68, 4, BLACK, LIGHTGRAY)
    c.text(8, 15, prompt[:64], BLUE, LIGHTGRAY)
    c.fill(0, H - 1, 80, 1, LIGHTGRAY)
    c.text(1, H - 1, "ENTER = continue     ESC = cancel", BLACK, LIGHTGRAY)
    return Frame(c, 1, H - 2, H - 2)


async def _ask(s: Session, title: str, prompt: str, *, lines: list[str] | None = None, mask: bool = False,
               maxlen: int = 40, upper: bool = False) -> str | None:
    return await input_line(s, lambda: _form(s, title, lines or [], prompt), 8, 16, 40, mask=mask, maxlen=maxlen,
                            upper=upper)


async def register(s: Session) -> Member | None:
    app = s.app
    if not app.settings.enable_registration:
        await message_box(s, "MEMBERSHIP", "New memberships are not being accepted on this service right now.")
        return None
    if not app.register_limiter.allow(s.term.peer):
        await message_box(s, "MEMBERSHIP", "Too many new memberships were created from your connection "
                          "recently. Please try again later.", error=True)
        return None
    intro = [
        "Welcome! Becoming a member takes about a minute.",
        "",
        "You will choose a display name and a password. The service will then",
        "assign you a MEMBER ID, which you will use to sign on and which other",
        "members use to send you mail.",
        "",
        "Membership is free. Press ESC at any prompt to cancel.",
    ]
    note = ""
    while True:
        name = await _ask(s, "NEW MEMBER ENROLLMENT", "Your display name (e.g. Pat Smith):",
                          lines=intro + ([""] + [f"*** {note}"] if note else []))
        if name is None:
            return None
        name = name.strip()
        if (p := display_name_problem(name)) is None:
            break
        note = p
    note = ""
    while True:
        pw1 = await _ask(s, "NEW MEMBER ENROLLMENT", "Choose a password (8 or more characters):", mask=True,
                         maxlen=72, lines=[f"Display name: {name}", "",
                                           "Choose something you have not used on other services.",
                                           "Passwords are stored only as a one-way Argon2id hash.",
                                           *([""] + [f"*** {note}"] if note else [])])
        if pw1 is None:
            return None
        if (p := password_problem(pw1)) is not None:
            note = p
            continue
        pw2 = await _ask(s, "NEW MEMBER ENROLLMENT", "Type the password again:", mask=True, maxlen=72,
                         lines=[f"Display name: {name}"])
        if pw2 is None:
            return None
        if pw1 != pw2:
            note = "The passwords did not match."
            continue
        break
    loc = await _ask(s, "NEW MEMBER ENROLLMENT", "Your ZIP code or city for weather (optional):",
                     lines=[f"Display name: {name}", "", "Used only to show your local weather.",
                            "Leave blank to use the service's default location."], maxlen=60)
    if loc is None:
        return None
    try:
        m = await app.accounts.register(name, pw1, location_query=loc.strip()[:60])
    except ValueError as e:
        await message_box(s, "ENROLLMENT", str(e), error=True)
        return None
    # Show the assigned member ID prominently: it is needed to sign on.
    H = s.layout_height
    while True:
        c = _form(s, "WELCOME TO THE SERVICE", [
            f"Thank you, {m.display_name}. Your membership is ready.", "",
            "Your MEMBER ID is:", "", "", "",
            "Please write it down. You will need it, with your password, every",
            "time you sign on. Other members can write to you at this ID.",
        ], "Type your new member ID to confirm you have it:").canvas
        c.box(30, 7, 20, 3, YELLOW, RED, double=True)
        c.center(8, m.member_id, WHITE, RED, x=31, w=18)
        conf = await input_line(s, lambda c=c: Frame(c, 1, H - 2, H - 2), 8, 16, 20, upper=True, maxlen=12)
        if conf is None or normalize_id(conf) == m.member_id:
            break
    res = await app.accounts.authenticate(m.member_id, pw1, ip=s.term.peer, protocol=s.term.protocol)
    return res.member


async def confirmation(s: Session) -> None:
    """The 'connection established' confirmation shown after a successful sign-on."""
    m = s.member
    assert m is not None
    H = s.layout_height
    c = Canvas(80, H)
    c.fill(0, 0, 80, H, BLUE)
    c.fill(0, 0, 80, 1, CYAN)
    c.text(1, 0, s.app.settings.service_name[:40], WHITE, CYAN)
    c.box(12, 5, 56, 11, YELLOW, BLUE, double=True, title="SIGN-ON COMPLETE")
    c.center(7, f"Welcome, {m.display_name}!", WHITE, BLUE, x=13, w=54)
    c.center(8, f"Member ID {m.member_id}", LIGHTCYAN, BLUE, x=13, w=54)
    if s.is_guest:
        c.center(10, "You are visiting as a GUEST.", YELLOW, BLUE, x=13, w=54)
        c.center(11, "Mail, posting and games scores need a membership.", WHITE, BLUE, x=13, w=54)
    else:
        c.center(10, f"This is sign-on number {m.session_count}.", WHITE, BLUE, x=13, w=54)
        mail = "You have NEW MAIL waiting." if s.unread_mail else "You have no new mail."
        c.center(11, mail, YELLOW if s.unread_mail else WHITE, BLUE, x=13, w=54)
    mode = "HISTORICAL (simulated 1990)" if s.mode == "historical" else "LIVE (today's information)"
    c.center(13, f"Information mode: {mode}", LIGHTGREEN, BLUE, x=13, w=54)
    c.center(17, "Your front page is ready.", WHITE, BLUE)
    c.fill(0, H - 1, 80, 1, LIGHTGRAY)
    c.text(1, H - 1, "Press any key to continue", BLACK, LIGHTGRAY)
    await s.present(c)
    await s.read_key(3)
