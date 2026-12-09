"""Directory, JUMP index, advertisements, members online, announcements, statistics."""

from __future__ import annotations

import time

from sqlalchemy import func, select

from ... import __version__
from ...db.models import Member, Order, Post, Topic
from ...term.canvas import LIGHTCYAN, LIGHTGRAY, LIGHTGREEN, WHITE, YELLOW, wrap
from ..kit import (
    BACK,
    BODY_BG,
    MenuItem,
    MenuState,
    Nav,
    Screen,
    command_for,
    draw_menu,
    menu_key,
    new_frame,
    note,
    pager,
    push,
    read_menu_key,
)
from ..session import Session
from .common import fmt_time

AREAS = [
    ("NEWS", "News", "national, world, business, technology, science"),
    ("WEATHER", "Weather", "conditions, forecasts and alerts"),
    ("SPORTS", "Sports", "scores, schedules and headlines"),
    ("MARKETS", "Money & Markets", "quotes, currencies, calculators"),
    ("MAIL", "Message Center", "member-to-member mail"),
    ("BOARDS", "Bulletin Boards", "discussions on every subject"),
    ("SHOP", "Shopping", "the 1990 mail-order mall (simulation)"),
    ("GAMES", "Games", "labyrinth, trivia, checkers and more"),
    ("MEMBER", "Member Services", "your account and settings"),
    ("ONLINE", "Who's Signed On", "members connected now"),
    ("ANNOUNCEMENTS", "Service Announcements", "news from the operators"),
    ("ABOUT", "About This Service", "history, credits and disclaimers"),
]


class Directory(Screen):
    """The MENU: the service directory."""

    title = "SERVICE DIRECTORY"
    jump = "MENU"
    help_topic = "menu"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        from ..navigator import resolve_jump

        items = [MenuItem(f"{name:<24}{desc}", word, detail=word) for word, name, desc in AREAS]
        if s.member and s.member.is_sysop:
            items.append(MenuItem(f"{'SysOp Functions':<24}system operator tools", "SYSOP", detail="SYSOP",
                                  color=YELLOW))
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number, or J to JUMP by word")
            f.canvas.text(2, f.top, "WHERE WOULD YOU LIKE TO GO?", YELLOW, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, width=74)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                scr = await resolve_jump(s, r.value)
                if scr is not None:
                    return push(scr)
                continue
            if r == "moved":
                continue
            nav = command_for(k)
            if nav is not None:
                if nav.kind == "menu":
                    continue
                return nav


class JumpIndex(Screen):
    title = "JUMP INDEX"
    jump = "INDEX"
    help_topic = "jump"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        from ..navigator import jump_words

        words = [w for w in jump_words().values() if not w.sysop or (s.member and s.member.is_sysop)]
        words.sort(key=lambda w: w.word)
        items = [MenuItem(f"{w.word:<14} {w.description}"[:36], w) for w in words]
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number  N=next page  U=previous page")
            f.canvas.text(2, f.top, "A-Z INDEX OF JUMP WORDS  (press J anywhere and type one)", YELLOW, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, two_col=True, width=76, x=3)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                return push(r.value.factory())
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class AdPage(Screen):
    title = "ADVERTISEMENT"
    help_topic = "ads"
    show_ad = False

    def __init__(self, ad_id: int) -> None:
        self.ad_id = ad_id

    async def run(self, s: Session) -> Nav:
        ad = await s.app.ads.get(self.ad_id)
        if ad is None:
            return BACK
        await s.app.ads.count_view(ad.id)
        lines = [(ad.headline, YELLOW), (f"from {ad.advertiser}", LIGHTCYAN), ("", WHITE)]
        lines += [(ln, WHITE) for ln in wrap(ad.body or ad.tagline, 74)]
        lines += [("", WHITE), ("Advertisements on this service are fictional period pieces or house notices.",
                                LIGHTGRAY)]
        nav = await pager(s, "LOOK: " + ad.advertiser.upper()[:22], lines, ad=False)
        return nav if isinstance(nav, Nav) else BACK


class WhosOnline(Screen):
    title = "WHO'S SIGNED ON"
    jump = "ONLINE"
    help_topic = "general"

    async def run(self, s: Session) -> Nav:
        rows: list[tuple[str, int]] = [(f"{'MEMBER ID':<10} {'NAME':<28} {'ON FOR':>8}  WHERE", YELLOW)]
        for x in list(s.app.hub.sessions.values()):
            m = getattr(x, "member", None)
            if m is None:
                continue
            mins = int((time.time() - x.connected_at) // 60)
            rows.append((f"{m.member_id:<10} {m.display_name[:28]:<28} {mins:>5} min  {x.screen_title[:20]}", WHITE))
        rows.append(("", WHITE))
        rows.append((f"{len(rows) - 2} member(s) signed on.", LIGHTCYAN))
        nav = await pager(s, self.title, rows, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK


class MemberDirectory(Screen):
    title = "MEMBER DIRECTORY"
    jump = "DIRECTORY"
    help_topic = "mail"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        from .mail import _ask

        q = await _ask(s, "MEMBER DIRECTORY", "Search by name or member ID (blank = everyone):")
        if q is None:
            return BACK
        found = [m for m in await s.app.accounts.search(q, 300) if m.status == "active"]
        items = [MenuItem(f"{m.member_id:<10} {m.display_name}", m.member_id) for m in found]
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a member to see their profile")
            f.canvas.text(2, f.top, f"{len(items)} member(s) found", LIGHTCYAN, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, two_col=True, width=76, x=3)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                return push(MemberProfile(r.value))
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class MemberProfile(Screen):
    title = "MEMBER PROFILE"
    help_topic = "general"

    def __init__(self, member_id: str) -> None:
        self.member_id = member_id

    async def run(self, s: Session) -> Nav:
        m = await s.app.accounts.get(self.member_id)
        if m is None:
            return BACK
        async with s.app.db.session() as ds:
            posts = (await ds.execute(select(func.count(Post.id)).where(Post.author_pk == m.id))).scalar_one()
        online = bool(s.app.hub.by_member(m.member_id))
        lines = [(f"{m.display_name}", YELLOW), (f"Member ID {m.member_id}", LIGHTCYAN), ("", WHITE),
                 (f"Member since     {m.created_at:%B %Y}", WHITE), (f"Bulletin notes   {posts}", WHITE),
                 (f"Role             {m.role.title()}", WHITE),
                 (f"Signed on now    {'YES' if online else 'no'}", LIGHTGREEN if online else WHITE), ("", WHITE)]
        if m.profile:
            lines.append(("ABOUT ME", YELLOW))
            lines += [(ln, WHITE) for ln in wrap(m.profile, 74)]
        can_mail = s.member is not None and not s.is_guest and m.member_id != s.member.member_id
        r = await pager(s, self.title, lines, extra_keys={"w": "write"} if can_mail else None,
                        prompt="W=write to this member   B=back" if can_mail else "")
        if r == "write":
            from .mail import Compose

            return Nav("replace", Compose(to=m.member_id))
        return r if isinstance(r, Nav) else BACK


class Announcements(Screen):
    title = "ANNOUNCEMENTS"
    jump = "ANNOUNCEMENTS"
    help_topic = "general"

    async def run(self, s: Session) -> Nav:
        anns = await s.app.announcements.current(s.mode)
        lines: list[tuple[str, int]] = []
        motd = s.app.config.get("motd")
        if motd:
            lines += [("MESSAGE OF THE DAY", YELLOW)] + [(ln, WHITE) for ln in wrap(motd, 74)] + [("", WHITE)]
        for a in anns:
            lines.append((a.title.upper() + ("   (FICTIONAL PERIOD ANNOUNCEMENT)" if a.fictional else ""), YELLOW))
            if a.created_at and not a.fictional:
                lines.append((f"Posted {fmt_time(s, a.created_at)}", LIGHTGRAY))
            lines += [(ln, WHITE) for ln in wrap(a.body, 74)]
            lines.append(("", WHITE))
        if not lines:
            lines.append(("There are no announcements right now.", WHITE))
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK


class ServiceStats(Screen):
    title = "SERVICE STATISTICS"
    jump = "STATS"
    help_topic = "general"

    async def run(self, s: Session) -> Nav:
        app = s.app
        async with app.db.session() as ds:
            members = (await ds.execute(select(func.count(Member.id)))).scalar_one()
            topics = (await ds.execute(select(func.count(Topic.id)))).scalar_one()
            posts = (await ds.execute(select(func.count(Post.id)))).scalar_one()
            orders = (await ds.execute(select(func.count(Order.id)))).scalar_one()
        news = len(await app.news.headlines(None, 10000))
        up = int(time.time() - (app.started_at or time.time()))
        lines = [("SERVICE STATISTICS", YELLOW), ("", WHITE),
                 (f"Members                 {members:>8,}", WHITE),
                 (f"Signed on now           {len(app.hub.sessions):>8,}", WHITE),
                 (f"Bulletin board topics   {topics:>8,}", WHITE),
                 (f"Bulletin board notes    {posts:>8,}", WHITE),
                 (f"News stories on file    {news:>8,}", WHITE),
                 (f"Simulated orders        {orders:>8,}", WHITE),
                 (f"Up for                  {up // 86400}d {up % 86400 // 3600}h {up % 3600 // 60}m", WHITE),
                 (f"Software version        {__version__}", WHITE)]
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK


class About(Screen):
    title = "ABOUT THIS SERVICE"
    jump = "ABOUT"
    help_topic = "general"

    async def run(self, s: Session) -> Nav:
        text = (
            f"{s.app.settings.service_name} is running Prodigy Classic Revival {__version__}, an independent, "
            "open-source community recreation of the look and feel of the consumer online services of "
            "around 1990 - and in particular the PRODIGY service, which IBM and Sears launched nationwide in "
            "1990.\n\nThis project is not affiliated with, endorsed by or connected to Prodigy Services "
            "Company or any of its successors. 'Prodigy' is used only to describe the historical service "
            "that inspired it. No original Prodigy software, artwork, fonts or text are included: every "
            "screen, advertisement, product and game here was created for this project.\n\n"
            "Original PRODIGY screens were drawn with NAPLPS graphics by a dedicated program; this service "
            "is an ANSI text interpretation for ordinary Telnet and SSH terminal programs.\n\n"
            "In LIVE mode, news, weather, sports and market information are current and always credited "
            "to their sources. In HISTORICAL mode, the date is set back and the news desk shows "
            "retrospectives written for this project, clearly labelled.\n\n"
            "Source code: https://github.com/tobrz/prodigy-classic-revival (MIT License)."
        )
        lines = [(ln, WHITE) for ln in wrap(text, 74)]
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK

