"""Member Services: account information and preferences."""

from __future__ import annotations

from ...services.accounts import display_name_problem
from ...term.canvas import BLACK, LIGHTCYAN, LIGHTGRAY, LIGHTGREEN, WHITE, YELLOW, wrap
from ..kit import (
    BACK,
    BODY_BG,
    MenuItem,
    MenuState,
    Nav,
    Screen,
    command_for,
    draw_menu,
    edit_text,
    input_line,
    menu_key,
    message_box,
    new_frame,
    note,
    pager,
    push,
    read_menu_key,
)
from ..session import Session
from .common import fmt_time


def _member_only(s: Session) -> bool:
    return s.member is not None and not s.is_guest


async def _ask(s: Session, title: str, prompt: str, *, initial: str = "", mask: bool = False, maxlen: int = 40,
               upper: bool = False) -> str | None:
    def draw():
        f = new_frame(s, title, ad=False)
        f.canvas.box(8, 7, 64, 6, BLACK, LIGHTGRAY, double=True, title=title[:30])
        f.canvas.text(11, 9, prompt[:58], BLACK, LIGHTGRAY)
        return f

    return await input_line(s, draw, 11, 10, 44, initial=initial, mask=mask, maxlen=maxlen, upper=upper)


class MemberServices(Screen):
    title = "MEMBER SERVICES"
    jump = "MEMBER"
    help_topic = "member"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        from .misc import Announcements, ServiceStats

        while True:
            mem = _member_only(s)
            items = [
                MenuItem("Your account information", "info"),
                MenuItem("Change your password", "password", enabled=mem),
                MenuItem("Change your display name", "name", enabled=mem),
                MenuItem("Your 'about me' profile", "profile", enabled=mem),
                MenuItem("Preferred weather location", "location", enabled=mem),
                MenuItem("Terminal settings", "terminal"),
                MenuItem("Information mode (live / historical)", "mode"),
                MenuItem("Your PATH list", "path", enabled=mem),
                MenuItem("Your recent sign-ons", "history", enabled=mem),
                MenuItem("Service announcements", "ann"),
                MenuItem("Service statistics", "stats"),
            ]
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number")
            per = draw_menu(f, items, self.st, y=1)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                v = r.value
                if v == "info":
                    return push(AccountInfo())
                if v == "password":
                    return push(ChangePassword())
                if v == "terminal":
                    return push(TerminalSettings())
                if v == "mode":
                    return push(ModeSwitch())
                if v == "path":
                    return push(PathEditor())
                if v == "history":
                    return push(LoginHistory())
                if v == "ann":
                    return push(Announcements())
                if v == "stats":
                    return push(ServiceStats())
                if v == "name":
                    name = await _ask(s, "DISPLAY NAME", "New display name:", initial=s.member.display_name, maxlen=30)
                    if name is None:
                        continue
                    if (p := display_name_problem(name.strip())) is not None:
                        self.st.message = p
                        continue
                    await s.app.accounts.update(s.member.id, display_name=name.strip())
                    s.member.display_name = name.strip()
                    self.st.message = "Your display name was changed."
                if v == "profile":
                    action, text = await edit_text(s, "ABOUT ME", initial=s.member.profile or "", max_chars=1000,
                                                   header_lines=["Tell other members a little about yourself."])
                    if action in ("send", "draft"):
                        from ...services.community import clean_text

                        await s.app.accounts.update(s.member.id, profile=clean_text(text, 1000))
                        s.member.profile = clean_text(text, 1000)
                        self.st.message = "Your profile was saved."
                if v == "location":
                    from .weather import WeatherMenu

                    return push(WeatherMenu())
                continue
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class AccountInfo(Screen):
    title = "ACCOUNT INFORMATION"
    jump = "MEMBER"
    help_topic = "member"

    async def run(self, s: Session) -> Nav:
        m = s.member
        assert m is not None
        lines = [(f"{m.display_name}", YELLOW), ("", WHITE),
                 (f"Member ID           {m.member_id}", WHITE),
                 (f"Membership type     {m.role.title()}{' (guest visit)' if s.is_guest else ''}", WHITE)]
        if not s.is_guest:
            lines += [(f"Member since        {fmt_time(s, m.created_at)}", WHITE),
                      (f"Sign-ons            {m.session_count}", WHITE),
                      (f"Weather location    {m.location_name or m.location_query or '(service default)'}", WHITE),
                      (f"Unread mail         {s.unread_mail}", WHITE)]
        lines += [(f"Terminal            {s.term.protocol.upper()}  {s.term.width}x{s.term.height}  "
                   f"type '{s.term.term_type or 'unknown'}'", WHITE),
                  (f"Character set       {s.charset.upper()}   display {s.renderer.mode.upper()}", WHITE),
                  (f"Information mode    {s.mode.upper()}", WHITE)]
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK


class ChangePassword(Screen):
    title = "CHANGE PASSWORD"
    jump = "PASSWORD"
    help_topic = "member"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        if not _member_only(s):
            return BACK
        old = await _ask(s, "CHANGE PASSWORD", "Your CURRENT password:", mask=True, maxlen=72)
        if old is None:
            return BACK
        new1 = await _ask(s, "CHANGE PASSWORD", "NEW password (8 or more characters):", mask=True, maxlen=72)
        if new1 is None:
            return BACK
        new2 = await _ask(s, "CHANGE PASSWORD", "NEW password again:", mask=True, maxlen=72)
        if new2 is None:
            return BACK
        if new1 != new2:
            await message_box(s, "CHANGE PASSWORD", "The new passwords did not match. Nothing was changed.", error=True)
            return BACK
        err = await s.app.accounts.change_password(s.member.id, old, new1)
        await message_box(s, "CHANGE PASSWORD", err or "Your password has been changed.", error=bool(err))
        return BACK


class TerminalSettings(Screen):
    title = "TERMINAL SETTINGS"
    jump = "TERMINAL"
    help_topic = "member"
    show_ad = False

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        while True:
            items = [
                MenuItem("IBM PC character set (CP437) - SyncTERM, NetRunner, DOS", ("charset", "cp437")),
                MenuItem("Unicode (UTF-8) - modern terminals, PuTTY, macOS, Linux", ("charset", "utf-8")),
                MenuItem("Plain ASCII lines and boxes", ("charset", "ascii")),
                MenuItem("Full-screen ANSI display (color, cursor positioning)", ("mode", "ansi")),
                MenuItem("Plain text display, no escape codes (dumb terminals)", ("mode", "plain")),
                MenuItem("Color ON", ("color", True)),
                MenuItem("Color OFF (monochrome)", ("color", False)),
            ]
            f = new_frame(s, self.title, ad=False, jump=self.jump, prompt="Choose a setting. It takes effect at once.")
            f.canvas.text(2, f.top, f"Now: {s.charset.upper()}, {s.renderer.mode.upper()}, color "
                          f"{'ON' if s.renderer.color else 'OFF'}.  Test: ┌─┐ │█│ └─┘ ░▒▓ ♠♥♦♣", LIGHTCYAN, BODY_BG)
            per = draw_menu(f, items, self.st, y=2)
            f.canvas.text(2, f.bottom - 2, "If the test boxes above look wrong, try another character set.",
                          LIGHTGRAY, BODY_BG)
            if self.st.message:
                note(f, self.st.message)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                what, val = r.value
                cs, mode, color = s.charset, s.renderer.mode, s.renderer.color
                if what == "charset":
                    cs = val
                elif what == "mode":
                    mode = val
                else:
                    color = val
                s.set_terminal(cs, mode, color)
                if _member_only(s):
                    await s.app.accounts.update(s.member.id, term_charset=cs, term_mode=mode, term_color=color)
                    s.member.term_charset, s.member.term_mode, s.member.term_color = cs, mode, color
                self.st.message = "Saved." if _member_only(s) else "Changed for this visit."
                continue
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class ModeSwitch(Screen):
    title = "INFORMATION MODE"
    jump = "MODE"
    help_topic = "historical"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        year = s.app.settings.historical_year
        lines = [("LIVE MODE", YELLOW),
                 ("Today's date, today's news, current weather, scores and markets.", WHITE), ("", WHITE),
                 (f"HISTORICAL MODE ({year})", YELLOW)]
        lines += [(ln, WHITE) for ln in wrap(
            f"The service date is set back to {year}. The news desk shows retrospectives of real events of "
            f"{year} written for this project (not archival copy). Announcements and advertisements are "
            "fictional period pieces. Weather, scores and markets stay live and are labelled as such.", 74)]
        lines += [("", WHITE), (f"You are in {s.mode.upper()} mode.", LIGHTGREEN)]
        r = await pager(s, self.title, lines, ad=False, extra_keys={"1": "live", "2": "historical"},
                        prompt="1 = LIVE mode   2 = HISTORICAL mode   B = back")
        if r in ("live", "historical"):
            s.mode = r
            if _member_only(s):
                await s.app.accounts.update(s.member.id, info_mode=r)
                s.member.info_mode = r
            return Nav("home")
        return r if isinstance(r, Nav) else BACK


class PathEditor(Screen):
    title = "YOUR PATH"
    jump = "PATH"
    help_topic = "member"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        if not _member_only(s):
            return BACK
        from ..navigator import jump_words

        while True:
            words = list(s.member.path_words or [])
            lines = [("Your PATH is a list of places you visit often. Press P on any screen to go", WHITE),
                     ("to the next one in turn.", WHITE), ("", WHITE)]
            lines += [(f"  {i + 1:>2}. {w}", LIGHTCYAN) for i, w in enumerate(words)] or [("  (empty)", LIGHTGRAY)]
            r = await pager(s, self.title, lines, ad=False, extra_keys={"a": "add", "r": "remove", "c": "clear"},
                            prompt="A=add a JUMP word  R=remove  C=clear  B=back")
            if r == "add":
                w = await _ask(s, "PATH", "JUMP word to add:", maxlen=20, upper=True)
                if w and w.strip() in jump_words() and len(words) < 20:
                    words.append(w.strip())
                elif w:
                    await message_box(s, "PATH", f'"{w}" is not a JUMP word. See JUMP: INDEX.')
                    continue
            elif r == "remove":
                w = await _ask(s, "PATH", "JUMP word (or number) to remove:", maxlen=20, upper=True)
                if w and w.isdigit() and 1 <= int(w) <= len(words):
                    words.pop(int(w) - 1)
                elif w in words:
                    words.remove(w)
            elif r == "clear":
                words = []
            else:
                return r if isinstance(r, Nav) else BACK
            await s.app.accounts.update(s.member.id, path_words=words)
            s.member.path_words = words
            s.path_index = -1


class LoginHistory(Screen):
    title = "RECENT SIGN-ONS"
    jump = "MEMBER"
    help_topic = "member"

    async def run(self, s: Session) -> Nav:
        events = await s.app.accounts.login_history(s.member.id, 30)
        lines = [(f"{'WHEN':<14} {'FROM':<20} {'VIA':<7} RESULT", YELLOW)]
        for e in events:
            lines.append((f"{fmt_time(s, e.at):<14} {e.ip[:20]:<20} {e.protocol:<7} "
                          f"{'signed on' if e.success else 'FAILED: ' + e.detail}", WHITE if e.success else YELLOW))
        lines.append(("", WHITE))
        lines.append(("If you see sign-ons you do not recognize, change your password at once.", LIGHTGRAY))
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK
