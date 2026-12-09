"""Today's Highlights - the front page shown after sign-on. Refreshes itself while idle."""

from __future__ import annotations

import asyncio
import contextlib

from ...term.canvas import LIGHTCYAN, LIGHTGREEN, LIGHTRED, WHITE, YELLOW
from ..kit import (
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
    push,
    read_menu_key,
)
from ..session import Session
from .common import age, historical_items, member_location

LABEL_COLORS = {"NEWS": LIGHTCYAN, "WORLD": LIGHTCYAN, "WEATHER": LIGHTGREEN, "SPORTS": YELLOW, "MARKETS": LIGHTGREEN,
                "BOARDS": WHITE, "GAMES": YELLOW, "MAIL": LIGHTRED, "SERVICE": WHITE, "RETRO": LIGHTCYAN}


class Highlights(Screen):
    title = "TODAY'S HIGHLIGHTS"
    jump = "HIGHLIGHTS"
    help_topic = "highlights"

    def __init__(self) -> None:
        self.st = MenuState()

    async def gather(self, s: Session) -> list[MenuItem]:
        from . import boards, finance, games, mail, misc, news, sports, weather

        app = s.app
        items: list[MenuItem] = []

        def add(label: str, text: str, target, color: int | None = None) -> None:
            items.append(MenuItem(f"{label:<8} {text}"[:70], target, color=color or LABEL_COLORS.get(label, WHITE)))

        # -- news ------------------------------------------------------------------------------
        if s.mode == "historical":
            for h in historical_items()[:4]:
                add("RETRO", f"{h.title}  ({h.date[5:7]}/{h.date[8:]}/{h.date[2:4]})", news.HistoricalArticle(h.id))
        else:
            top = await app.news.top_mixed(4)
            for n in top:
                add("NEWS" if n.category != "world" else "WORLD", n.title, news.Article(n.id))
            if not top:
                add("NEWS", "Headlines are being gathered. Please check back shortly.", news.NewsMenu())
        # -- weather ---------------------------------------------------------------------------
        wtext = "Weather information is temporarily unavailable."
        try:
            loc = await asyncio.wait_for(member_location(s), 6)
            if loc is not None:
                rep, stale, _ = await asyncio.wait_for(app.weather.report(loc), 8)
                cur = rep.get("current") or {}
                per = (rep.get("periods") or [{}])[0]
                t = f"{cur['temp']}°{rep['temp_unit']} " if cur.get("temp") is not None else ""
                cond = cur.get("conditions") or ""
                nxt = f"{per.get('name', '')}: {per.get('short', '')}" if per else ""
                wtext = f"{loc.name}: {t}{cond}. {nxt}".replace(" .", ".")
                if stale:
                    wtext = "(OLD) " + wtext
        except Exception:  # noqa: S110 - never break the front page
            pass
        add("WEATHER", wtext, weather.WeatherReport())
        # -- sports ----------------------------------------------------------------------------
        sp = None
        with contextlib.suppress(Exception):
            sp = await sports.latest_final(s)
        if sp:
            add("SPORTS", sp, sports.SportsMenu())
        else:
            heads = await app.news.headlines("sports", 1)
            add("SPORTS", heads[0].title if heads else "Scores, schedules and sports news.",
                news.Article(heads[0].id) if heads else sports.SportsMenu())
        # -- markets ---------------------------------------------------------------------------
        add("MARKETS", await finance.highlight_line(s), finance.FinanceMenu())
        # -- community -------------------------------------------------------------------------
        feats = await app.boards.featured(1)
        if feats:
            t, bname = feats[0]
            add("BOARDS", f'"{t.subject}" on {bname} ({t.post_count} note{"s" if t.post_count != 1 else ""})', boards.TopicView(t.id))
        else:
            add("BOARDS", "Start a conversation on the bulletin boards!", boards.BoardList())
        game = app.config.get("featured_game", "maze")
        gname, gscreen = games.featured(game)
        add("GAMES", f"Featured game: {gname}", gscreen)
        if s.member and not s.is_guest:
            n = s.unread_mail
            add("MAIL", f"You have {n} new message{'s' if n != 1 else ''}." if n else "No new mail. Write to a friend!",
                mail.MailMenu(), LIGHTRED if n else WHITE)
        anns = await app.announcements.current(s.mode)
        if anns:
            tag = " (fictional)" if anns[0].fictional else ""
            add("SERVICE", anns[0].title + tag, misc.Announcements())
        return items

    async def run(self, s: Session) -> Nav:
        await s.refresh_mail_count()
        items = await self.gather(s)
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number, or use the commands below")
            now = s.now()
            name = s.member.display_name if s.member else ""
            hello = "Good morning" if now.hour < 12 else ("Good afternoon" if now.hour < 17 else "Good evening")
            f.canvas.text(2, f.top, now.strftime("%A, %B %d, %Y").replace(" 0", " ").upper(), YELLOW, BODY_BG)
            g = f"{hello}, {name}!"[:38]
            f.canvas.text(78 - len(g), f.top, g, WHITE, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, x=3, width=75)
            if s.mode == "live":
                last, stale, _ = await s.app.news.category_status("national")
                tag = f"News updated {age(last)}" + ("  (some sources not current)" if stale and last else "")
                f.canvas.text(3, f.bottom - 1, tag[:60], LIGHTCYAN, BODY_BG)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 60)
            if k is None or k.name in ("notify", "resize"):
                if k is not None and k.name == "notify":
                    s.pop_notices("mail")
                items = await self.gather(s)  # periodic auto-update
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                return push(r.value)
            if r == "moved":
                continue
            nav = command_for(k)
            if nav is not None:
                if nav.kind == "back":
                    self.st.message = "This is the first page. Press M for the MENU or J to JUMP."
                    continue
                if nav.kind == "home":
                    items = await self.gather(s)
                    continue
                return nav
