"""SysOp functions (role-based: sysops only; moderators moderate from the boards themselves).

Provider credentials are deliberately NOT editable here: secrets typed into a Telnet session
would cross the network in clear text. They live in the environment / .env file instead.
"""

from __future__ import annotations

import time

from sqlalchemy import select

from ...db.models import AuditLog
from ...providers.news import CATEGORIES
from ...services.accounts import audit
from ...term.canvas import BLACK, LIGHTCYAN, LIGHTGRAY, LIGHTGREEN, LIGHTRED, WHITE, YELLOW, wrap
from ..kit import (
    BACK,
    BODY_BG,
    MenuItem,
    MenuState,
    Nav,
    Screen,
    command_for,
    confirm,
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
from .common import age, fmt_time


def _is_sysop(s: Session) -> bool:
    return s.member is not None and s.member.is_sysop and not s.is_guest


async def _ask(s: Session, title: str, prompt: str, initial: str = "", maxlen: int = 60, upper: bool = False) -> str | None:
    def draw():
        f = new_frame(s, title, ad=False)
        f.canvas.box(4, 7, 72, 6, BLACK, LIGHTGRAY, double=True, title=title[:30])
        f.canvas.text(7, 9, prompt[:66], BLACK, LIGHTGRAY)
        return f

    v = await input_line(s, draw, 7, 10, 66, initial=initial, maxlen=maxlen, upper=upper)
    return v.strip() if v is not None else None


class _AdminMenu(Screen):
    show_ad = False
    help_topic = "sysop"

    def __init__(self) -> None:
        self.st = MenuState()

    async def items(self, s: Session) -> list[MenuItem]:  # pragma: no cover - abstract
        raise NotImplementedError

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:  # pragma: no cover - abstract
        raise NotImplementedError

    header = ""
    prompt = "Choose a number"

    async def run(self, s: Session) -> Nav:
        if not _is_sysop(s):
            return BACK
        while True:
            items = await self.items(s)
            f = new_frame(s, self.title, ad=False, jump="SYSOP", prompt=self.prompt)
            if self.header:
                f.canvas.text(2, f.top, self.header[:76], LIGHTCYAN, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, width=74)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 60)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                nav = await self.choose(s, r)
                if nav is not None:
                    return nav
                continue
            if r == "moved":
                continue
            nav = await self.extra_key(s, k)
            if nav is not None:
                return nav
            if (nav := command_for(k)) is not None:
                return nav

    async def extra_key(self, s: Session, k) -> Nav | None:
        return None


class SysopMenu(_AdminMenu):
    title = "SYSOP FUNCTIONS"
    jump = "SYSOP"
    header = "System operator tools. Every change is written to the audit log."

    async def items(self, s: Session) -> list[MenuItem]:
        return [MenuItem("Members", "members"), MenuItem("Bulletin boards", "boards"),
                MenuItem("News sources", "news"), MenuItem("Data providers & refresh", "providers"),
                MenuItem("Announcements", "ann"), MenuItem("Advertisements", "ads"),
                MenuItem(f"Active sessions ({len(s.app.hub.sessions)})", "sessions"), MenuItem("Audit log", "audit"),
                MenuItem("Service settings", "settings")]

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        return push({"members": MembersAdmin, "boards": BoardsAdmin, "news": NewsAdmin, "providers": ProvidersAdmin,
                     "ann": AnnouncementsAdmin, "ads": AdsAdmin, "sessions": SessionsAdmin, "audit": AuditView,
                     "settings": SettingsAdmin}[item.value]())


class MembersAdmin(_AdminMenu):
    title = "MEMBERS"
    prompt = "Choose a member   S=search"

    def __init__(self) -> None:
        super().__init__()
        self.query = ""

    @property
    def header(self) -> str:  # type: ignore[override]
        return f'Search: "{self.query}"' if self.query else "All members"

    async def items(self, s: Session) -> list[MenuItem]:
        return [MenuItem(f"{m.member_id:<10} {m.display_name[:26]:<26} {m.role:<9} {m.status}", m.member_id,
                         color=LIGHTRED if m.status != "active" else (YELLOW if m.role != "member" else WHITE))
                for m in await s.app.accounts.search(self.query, 500)]

    async def extra_key(self, s: Session, k) -> Nav | None:
        if k.is_char and k.char.lower() == "s":
            self.query = await _ask(s, "SEARCH MEMBERS", "Name or member ID contains:") or ""
            self.st = MenuState()
        return None

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        return push(MemberAdmin(item.value))


class MemberAdmin(_AdminMenu):
    title = "MEMBER"

    def __init__(self, member_id: str) -> None:
        super().__init__()
        self.member_id = member_id

    async def items(self, s: Session) -> list[MenuItem]:
        m = await s.app.accounts.get(self.member_id)
        if m is None:
            return []
        locked = m.locked_until is not None
        self.header = (f"{m.member_id}  {m.display_name}  role={m.role} status={m.status}  "
                       f"sign-ons={m.session_count} last={fmt_time(s, m.last_login_at)}")
        return [MenuItem("Reset password (issues a temporary password)", "reset"),
                MenuItem("Suspend membership" if m.status == "active" else "Reactivate membership", "status"),
                MenuItem("Make member / moderator / sysop", "role"), MenuItem("Clear sign-on lockout", "unlock",
                                                                             enabled=locked),
                MenuItem("Sign-on history", "history"), MenuItem("Disconnect now", "kick")]

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        m = await s.app.accounts.get(self.member_id)
        if m is None:
            return BACK
        actor = s.member.member_id
        if item.value == "reset":
            if await confirm(s, "RESET PASSWORD", f"Issue a temporary password for {m.member_id}?"):
                temp = await s.app.accounts.admin_reset_password(actor, m.member_id)
                await message_box(s, "TEMPORARY PASSWORD", f"Temporary password for {m.member_id}: {temp}   "
                                  "Give it to the member privately. They must change it at next sign-on.")
        elif item.value == "status":
            if m.member_id == actor:
                self.st.message = "You cannot suspend yourself."
                return None
            new = "suspended" if m.status == "active" else "active"
            if await confirm(s, "STATUS", f"Set {m.member_id} to {new}?"):
                await s.app.accounts.update(m.id, actor=actor, status=new)
                if new == "suspended":
                    for sess in s.app.hub.by_member(m.member_id):
                        sess.kicked = "Your membership has been suspended."
                        sess.notify("kick")
        elif item.value == "role":
            r = (await _ask(s, "ROLE", "member, moderator or sysop:", m.role, 10) or "").lower()
            if r in ("member", "moderator", "sysop") and r != m.role:
                if m.member_id == actor and r != "sysop":
                    self.st.message = "You cannot remove your own sysop role."
                    return None
                await s.app.accounts.update(m.id, actor=actor, role=r)
        elif item.value == "unlock":
            await s.app.accounts.update(m.id, actor=actor, locked_until=None)
            await audit(s.app.db, actor, "admin.unlock", m.member_id)
        elif item.value == "history":
            events = await s.app.accounts.login_history(m.id, 40)
            lines = [(f"{fmt_time(s, e.at):<14} {e.ip[:22]:<22} {e.protocol:<7} {'OK' if e.success else e.detail}",
                      WHITE if e.success else YELLOW) for e in events] or [("No sign-ons recorded.", WHITE)]
            await pager(s, f"SIGN-ONS: {m.member_id}", lines, ad=False)
        elif item.value == "kick":
            n = 0
            for sess in s.app.hub.by_member(m.member_id):
                sess.kicked = "You have been disconnected by the system operator."
                sess.notify("kick")
                n += 1
            await audit(s.app.db, actor, "admin.disconnect", m.member_id, f"{n} session(s)")
            self.st.message = f"{n} session(s) disconnected."
        return None


class BoardsAdmin(_AdminMenu):
    title = "BOARD MANAGEMENT"
    prompt = "Choose a board to edit   A=add a board"
    header = "Moderators remove notes and pin/close topics from inside each board."

    async def items(self, s: Session) -> list[MenuItem]:
        return [MenuItem(f"{b.name:<26} {'active' if b.active else 'HIDDEN':<7} sort {b.sort}", b.id,
                         color=WHITE if b.active else LIGHTGRAY) for b, _n, _ in await s.app.boards.boards(True)]

    async def extra_key(self, s: Session, k) -> Nav | None:
        if k.is_char and k.char.lower() == "a":
            name = await _ask(s, "NEW BOARD", "Board name:", maxlen=40)
            if name:
                desc = await _ask(s, "NEW BOARD", "Short description:", maxlen=120) or ""
                await s.app.boards.save_board(s.member, None, name=name, description=desc, sort=999)
        return None

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        b = await s.app.boards.board(item.value)
        if b is None:
            return None
        name = await _ask(s, "EDIT BOARD", "Name:", b.name, 40)
        if name is None:
            return None
        desc = await _ask(s, "EDIT BOARD", "Description:", b.description, 120)
        sort = await _ask(s, "EDIT BOARD", "Sort order (number):", str(b.sort), 5)
        active = await confirm(s, "EDIT BOARD", "Should this board be visible to members?")
        await s.app.boards.save_board(s.member, b.id, name=name or b.name, description=desc or "",
                                      sort=int(sort) if sort and sort.lstrip("-").isdigit() else b.sort, active=active)
        return None


class NewsAdmin(_AdminMenu):
    title = "NEWS SOURCES"
    prompt = "Choose a source to toggle/remove   A=add  R=refresh all now"

    async def items(self, s: Session) -> list[MenuItem]:
        out = []
        for f in await s.app.news.sources():
            state = "on " if f.enabled else "OFF"
            health = f"ok {age(f.last_ok_at)}" if not f.last_error else f"ERR x{f.fail_count}"
            out.append(MenuItem(f"{state} {f.category[:10]:<10} {f.name[:28]:<28} {health}", f.id,
                                color=(LIGHTRED if f.last_error else WHITE) if f.enabled else LIGHTGRAY))
        return out

    async def extra_key(self, s: Session, k) -> Nav | None:
        if k.is_char and k.char.lower() == "a":
            name = await _ask(s, "ADD NEWS SOURCE", "Source name (shown on every story):", maxlen=60)
            url = await _ask(s, "ADD NEWS SOURCE", "RSS/Atom feed URL (https://...):", maxlen=400) if name else None
            cat = (await _ask(s, "ADD NEWS SOURCE", f"Category ({', '.join(CATEGORIES)}):", maxlen=20) or "").lower() \
                if url else ""
            if name and url and cat:
                try:
                    f = await s.app.news.add_source(name, url, cat)
                    await audit(s.app.db, s.member.member_id, "admin.feed_add", name, url)
                    try:
                        n = await s.app.news.refresh_source(f.id)
                        self.st.message = f"Added. {n} stories fetched."
                    except Exception as e:
                        self.st.message = f"Added, but the first fetch failed: {str(e)[:40]}"
                except ValueError as e:
                    self.st.message = str(e)
                except Exception:
                    self.st.message = "That feed URL is already configured."
        elif k.is_char and k.char.lower() == "r":
            s.app.scheduler.trigger("news")
            await audit(s.app.db, s.member.member_id, "admin.refresh", "news")
            self.st.message = "News refresh started."
        return None

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        src = next((f for f in await s.app.news.sources() if f.id == item.value), None)
        if src is None:
            return None
        lines = [(src.name, YELLOW), (src.url, LIGHTCYAN), (f"Category {src.category}   enabled {src.enabled}", WHITE),
                 (f"Last OK {fmt_time(s, src.last_ok_at)}   last try {fmt_time(s, src.last_attempt_at)}", WHITE),
                 (f"Items in feed {src.item_count}   consecutive failures {src.fail_count}", WHITE),
                 (f"Last error: {src.last_error or 'none'}", LIGHTRED if src.last_error else WHITE)]
        r = await pager(s, "NEWS SOURCE", lines, ad=False, extra_keys={"t": "toggle", "d": "delete", "r": "refresh"},
                        prompt="T=enable/disable  R=refresh now  D=delete  B=back")
        if r == "toggle":
            await s.app.news.set_enabled(src.id, not src.enabled)
            await audit(s.app.db, s.member.member_id, "admin.feed_toggle", src.name, str(not src.enabled))
        elif r == "delete" and await confirm(s, "DELETE SOURCE", f"Remove {src.name}? Stored stories stay until they expire."):
            await s.app.news.remove_source(src.id)
            await audit(s.app.db, s.member.member_id, "admin.feed_delete", src.name)
        elif r == "refresh":
            try:
                n = await s.app.news.refresh_source(src.id)
                self.st.message = f"{n} new stories."
            except Exception as e:
                self.st.message = f"Refresh failed: {str(e)[:50]}"
        return None


class ProvidersAdmin(_AdminMenu):
    title = "DATA PROVIDERS"
    prompt = "Choose a job to run now"

    async def items(self, s: Session) -> list[MenuItem]:
        st = s.app.settings
        health = {h.name: h for h in await s.app.store.health()}
        self.header = (f"Scheduler leader: {'THIS INSTANCE' if s.app.scheduler.is_leader else await s.app.scheduler.leader()}")
        out = []
        for name, job in s.app.scheduler.jobs.items():
            h = health.get({"news": "news", "weather": "weather", "sports": "sports", "finance": "currency"}.get(name, name))
            last = time.strftime("%H:%M", time.localtime(job.last_ok)) if job.last_ok else "never"
            status = "RUNNING" if job.running else (f"ERR: {job.last_error[:22]}" if job.last_error else f"ok at {last}")
            hs = f" fails {h.consecutive_failures}" if h and h.consecutive_failures else ""
            out.append(MenuItem(f"{name:<9} every {int(job.interval // 60):>3} min  {status}{hs}"[:66], name,
                                color=LIGHTRED if job.last_error else LIGHTGREEN))
        out.append(MenuItem("Provider configuration (read only)", "_config", color=YELLOW))
        del st
        return out

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        if item.value == "_config":
            st = s.app.settings
            fin = s.app.finance
            lines = [("Provider settings come from the environment (.env). They cannot be edited", WHITE),
                     ("from a terminal session, so API keys never cross an unencrypted connection.", WHITE), ("", WHITE),
                     (f"WEATHER_PROVIDER      {st.weather_provider}   units {st.weather_units}", LIGHTCYAN),
                     (f"NWS_USER_AGENT        {'set' if st.nws_user_agent else 'NOT SET (recommended)'}", LIGHTCYAN),
                     (f"DEFAULT_LOCATION      {st.default_location}", LIGHTCYAN),
                     (f"SPORTS_PROVIDER       {st.sports_provider}  key: {'premium' if s.app.sports.premium else 'free public'}", LIGHTCYAN),
                     (f"SPORTS_LEAGUES        {','.join(s.app.sports.leagues)}", LIGHTCYAN),
                     (f"FINANCE_PROVIDER      {st.finance_provider}  quotes {'ON' if fin.quotes_configured else 'OFF'}", LIGHTCYAN),
                     (f"CURRENCY              base {st.currency_base}  {st.currency_symbols}", LIGHTCYAN),
                     (f"Refresh (s)           news {st.news_refresh_interval}  weather {st.weather_refresh_interval}  "
                      f"sports {st.sports_refresh_interval}  finance {st.finance_refresh_interval}", LIGHTCYAN)]
            for h in await s.app.store.health():
                lines.append((f"{h.name:<10} last ok {fmt_time(s, h.last_ok_at)}  failures {h.consecutive_failures}  "
                              f"{h.last_error[:30]}", WHITE if not h.last_error else LIGHTRED))
            await pager(s, "PROVIDER CONFIGURATION", lines, ad=False)
            return None
        if not s.app.scheduler.is_leader:
            self.st.message = "Jobs run on the scheduler leader instance."
        s.app.scheduler.trigger(item.value)
        await audit(s.app.db, s.member.member_id, "admin.refresh", item.value)
        self.st.message = f"{item.value} refresh started."
        return None


class AnnouncementsAdmin(_AdminMenu):
    title = "ANNOUNCEMENTS"
    prompt = "Choose one to edit   A=add"

    async def items(self, s: Session) -> list[MenuItem]:
        return [MenuItem(f"{'on ' if a.active else 'off'} {a.mode:<10} {a.title}", a.id,
                         color=WHITE if a.active else LIGHTGRAY) for a in await s.app.announcements.all()]

    async def _edit(self, s: Session, ann_id: int | None, title: str = "", body: str = "", mode: str = "all") -> None:
        t = await _ask(s, "ANNOUNCEMENT", "Title:", title, 60)
        if not t:
            return
        action, text = await edit_text(s, "ANNOUNCEMENT", initial=body, header_lines=[f"Title: {t}"], max_chars=2000)
        if action == "abort":
            return
        m = (await _ask(s, "ANNOUNCEMENT", "Show in mode: all, live or historical", mode, 12) or "all").lower()
        days = await _ask(s, "ANNOUNCEMENT", "Expire after how many days? (blank = never)", "", 4)
        ends = None
        if days and days.isdigit():
            from datetime import timedelta

            from ...db.models import utcnow

            ends = utcnow() + timedelta(days=int(days))
        await s.app.announcements.save(s.member.member_id, ann_id, title=t, body=text,
                                       mode=m if m in ("all", "live", "historical") else "all", active=True, ends_at=ends)

    async def extra_key(self, s: Session, k) -> Nav | None:
        if k.is_char and k.char.lower() == "a":
            await self._edit(s, None)
        return None

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        a = next((x for x in await s.app.announcements.all() if x.id == item.value), None)
        if a is None:
            return None
        r = await pager(s, "ANNOUNCEMENT", [(a.title, YELLOW)] + [(ln, WHITE) for ln in wrap(a.body, 74)], ad=False,
                        extra_keys={"e": "edit", "t": "toggle", "d": "delete"}, prompt="E=edit  T=on/off  D=delete  B=back")
        if r == "edit":
            await self._edit(s, a.id, a.title, a.body, a.mode)
        elif r == "toggle":
            await s.app.announcements.save(s.member.member_id, a.id, active=not a.active)
        elif r == "delete" and await confirm(s, "DELETE", "Delete this announcement?"):
            await s.app.announcements.delete(s.member.member_id, a.id)
        return None


class AdsAdmin(_AdminMenu):
    title = "ADVERTISEMENTS"
    prompt = "Choose an ad to edit   A=add"
    header = "Only an aggregate LOOK count is kept per ad. No per-member tracking."

    async def items(self, s: Session) -> list[MenuItem]:
        return [MenuItem(f"{'on ' if a.active else 'off'} w{a.weight} {a.headline[:46]:<46} {a.views:>5} looks", a.id,
                         color=WHITE if a.active else LIGHTGRAY) for a in await s.app.ads.all()]

    async def _edit(self, s: Session, ad=None) -> None:
        adv = await _ask(s, "AD", "Advertiser:", ad.advertiser if ad else "", 40)
        if not adv:
            return
        head = await _ask(s, "AD", "Headline (max 66 characters shown):", ad.headline if ad else "", 76)
        tag = await _ask(s, "AD", "Tagline:", ad.tagline if ad else "", 76)
        action, body = await edit_text(s, "AD INFORMATION PAGE", initial=ad.body if ad else "", max_chars=4000,
                                       header_lines=["The page members see when they press LOOK."])
        if action == "abort" or not head:
            return
        w = await _ask(s, "AD", "Rotation weight (1-10):", str(ad.weight if ad else 1), 2)
        await s.app.ads.save(s.member.member_id, ad.id if ad else None, advertiser=adv, headline=head, tagline=tag or "",
                             body=body, weight=max(1, min(10, int(w))) if w and w.isdigit() else 1, active=True)

    async def extra_key(self, s: Session, k) -> Nav | None:
        if k.is_char and k.char.lower() == "a":
            await self._edit(s)
        return None

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        ad = await s.app.ads.get(item.value)
        if ad is None:
            return None
        r = await pager(s, "ADVERTISEMENT", [(ad.headline, YELLOW), (ad.tagline, WHITE), ("", WHITE)] +
                        [(ln, WHITE) for ln in wrap(ad.body, 74)], ad=False,
                        extra_keys={"e": "edit", "t": "toggle", "d": "delete"}, prompt="E=edit  T=on/off  D=delete  B=back")
        if r == "edit":
            await self._edit(s, ad)
        elif r == "toggle":
            await s.app.ads.save(s.member.member_id, ad.id, active=not ad.active)
        elif r == "delete" and await confirm(s, "DELETE", "Delete this advertisement?"):
            await s.app.ads.delete(s.member.member_id, ad.id)
        return None


class SessionsAdmin(_AdminMenu):
    title = "ACTIVE SESSIONS"
    prompt = "Choose a session to disconnect it"

    async def items(self, s: Session) -> list[MenuItem]:
        out = []
        for sid, x in list(s.app.hub.sessions.items()):
            m = getattr(x, "member", None)
            who = m.member_id if m else "(signing on)"
            mins = int((time.time() - x.connected_at) // 60)
            idle = int(time.monotonic() - x.last_input)
            out.append(MenuItem(f"#{sid:<4} {who:<10} {x.term.protocol:<6} {x.term.peer[:18]:<18} {mins:>4}m "
                                f"idle {idle:>4}s {x.screen_title[:12]}"[:70], sid))
        return out

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        x = s.app.hub.sessions.get(item.value)
        if x is None or x is s:
            self.st.message = "That is your own session." if x is s else "That session has ended."
            return None
        if await confirm(s, "DISCONNECT", f"Disconnect session #{item.value}?"):
            x.kicked = "You have been disconnected by the system operator."
            x.notify("kick")
            await audit(s.app.db, s.member.member_id, "admin.disconnect", f"session {item.value}",
                        x.member.member_id if x.member else "")
        return None


class AuditView(Screen):
    title = "AUDIT LOG"
    show_ad = False
    help_topic = "sysop"

    async def run(self, s: Session) -> Nav:
        if not _is_sysop(s):
            return BACK
        async with s.app.db.session() as ds:
            rows = list((await ds.execute(select(AuditLog).order_by(AuditLog.at.desc()).limit(300))).scalars())
        lines = [(f"{fmt_time(s, r.at):<13} {r.actor:<9} {r.action:<24} {r.target[:16]:<16} {r.detail[:12]}",
                  YELLOW if r.action.startswith("admin") else WHITE) for r in rows] or [("Empty.", WHITE)]
        nav = await pager(s, self.title, lines, ad=False)
        return nav if isinstance(nav, Nav) else BACK


class SettingsAdmin(_AdminMenu):
    title = "SERVICE SETTINGS"

    async def items(self, s: Session) -> list[MenuItem]:
        c = s.app.config
        st = s.app.settings
        mode = c.get("default_mode") or st.default_mode
        guest = c.get("guest_access") or ("on" if st.enable_guest_access else "off")
        return [MenuItem(f"Default information mode: {mode.upper()}", "mode"),
                MenuItem(f"Guest access: {guest.upper()}", "guest"),
                MenuItem(f"Featured game: {c.get('featured_game', 'maze')}", "game"),
                MenuItem(f"Message of the day: {(c.get('motd') or '(none)')[:40]}", "motd")]

    async def choose(self, s: Session, item: MenuItem) -> Nav | None:
        c = s.app.config
        actor = s.member.member_id
        if item.value == "mode":
            cur = c.get("default_mode") or s.app.settings.default_mode
            new = "historical" if cur == "live" else "live"
            await c.set("default_mode", new, actor)
            s.app.settings.default_mode = new  # applies to new sessions
        elif item.value == "guest":
            cur = c.get("guest_access") or ("on" if s.app.settings.enable_guest_access else "off")
            await c.set("guest_access", "off" if cur == "on" else "on", actor)
        elif item.value == "game":
            g = (await _ask(s, "FEATURED GAME", "maze, daily, trivia, hangman, scramble, blackjack or checkers:",
                            c.get("featured_game", "maze"), 12) or "").lower()
            if g in ("maze", "daily", "trivia", "hangman", "scramble", "blackjack", "checkers"):
                await c.set("featured_game", g, actor)
        elif item.value == "motd":
            m = await _ask(s, "MESSAGE OF THE DAY", "Shown in Announcements (blank to clear):", c.get("motd"), 300)
            if m is not None:
                await c.set("motd", m, actor)
        return None
