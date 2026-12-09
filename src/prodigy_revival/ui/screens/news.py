"""News: categories, headline lists and article summaries."""

from __future__ import annotations

from ...providers.news import CATEGORIES, CATEGORY_TITLES
from ...term.canvas import LIGHTCYAN, LIGHTGRAY, LIGHTRED, WHITE, YELLOW, wrap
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
from .common import age, fmt_time, historical_items


class NewsMenu(Screen):
    title = "NEWS"
    jump = "NEWS"
    help_topic = "news"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        while True:
            items = [MenuItem("Top Headlines", None, detail="all categories")]
            for c in CATEGORIES:
                if s.mode == "historical":
                    n = len(historical_items(c))
                    items.append(MenuItem(CATEGORY_TITLES[c].title(), c, detail=f"{n} retrospectives",
                                          enabled=n > 0))
                    continue
                last, stale, nsrc = await s.app.news.category_status(c)
                if nsrc == 0:
                    items.append(MenuItem(CATEGORY_TITLES[c].title(), c, detail="no sources configured", enabled=False))
                else:
                    items.append(MenuItem(CATEGORY_TITLES[c].title(), c,
                                          detail=("updated " + age(last)) + (" - NOT CURRENT" if stale else "")))
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a news category")
            f.canvas.text(2, f.top, "THE NEWS DESK", YELLOW, BODY_BG)
            src = "Retrospectives written for this project" if s.mode == "historical" else \
                "Headlines and summaries from the sources each story credits"
            f.canvas.text(20, f.top, src, LIGHTGRAY, BODY_BG)
            per = draw_menu(f, items, self.st, y=2)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                return push(Headlines(r.value))
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class Headlines(Screen):
    help_topic = "news"

    def __init__(self, category: str | None) -> None:
        self.category = category
        self.title = CATEGORY_TITLES.get(category or "", "TOP HEADLINES")
        self.jump = (category or "HEADLINES").upper()
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        while True:
            if s.mode == "historical":
                hist = historical_items(self.category)
                items = [MenuItem(h.title, HistoricalArticle(h.id), detail=h.date) for h in hist]
                status = "HISTORICAL MODE: retrospectives written in 2026, not archival news copy."
                stale = False
            else:
                news = await s.app.news.headlines(self.category, 80) if self.category else await s.app.news.top_mixed(30)
                items = [MenuItem(n.title, Article(n.id), detail=n.source[:14]) for n in news]
                if self.category:
                    last, stale, nsrc = await s.app.news.category_status(self.category)
                    status = f"Updated {age(last)} - {nsrc} source{'s' if nsrc != 1 else ''}"
                    if nsrc == 0:
                        status = "No news sources are configured for this category."
                else:
                    last, stale, _ = await s.app.news.category_status("national")
                    status = f"Updated {age(last)}"
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a story by number   N=next page")
            f.canvas.text(2, f.top, status[:60], LIGHTRED if stale else LIGHTCYAN, BODY_BG)
            if stale and s.mode == "live":
                f.canvas.text(62, f.top, "* NOT CURRENT *", LIGHTRED, BODY_BG)
            if not items:
                f.canvas.text(4, f.top + 3, "No stories are available right now.", WHITE, BODY_BG)
                f.canvas.text(4, f.top + 4, "The news desk refreshes regularly; please try again later.", WHITE, BODY_BG)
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
                return push(r.value)
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class Article(Screen):
    title = "NEWS STORY"
    help_topic = "news"

    def __init__(self, item_id: int) -> None:
        self.item_id = item_id

    async def run(self, s: Session) -> Nav:
        n = await s.app.news.item(self.item_id)
        if n is None:
            return BACK
        lines: list[tuple[str, int]] = []
        for ln in wrap(n.title, 74):
            lines.append((ln, YELLOW))
        lines.append((f"{n.source}  -  {fmt_time(s, n.published_at)}  ({age(n.published_at)})", LIGHTCYAN))
        lines.append(("", WHITE))
        if n.summary:
            lines += [(ln, WHITE) for ln in wrap(n.summary, 74)]
        else:
            lines.append(("The source did not provide a summary for this story.", WHITE))
        lines.append(("", WHITE))
        lines.append(("Summary as published by the source. Read the full story at:", LIGHTGRAY))
        lines += [(ln, LIGHTCYAN) for ln in wrap(n.url or "(no link provided)", 74)]
        lines.append((f"Retrieved {fmt_time(s, n.fetched_at)}.", LIGHTGRAY))
        nav = await pager(s, n.category.upper() + " NEWS", lines, jump=n.category.upper())
        return nav if isinstance(nav, Nav) else BACK


class HistoricalArticle(Screen):
    title = "RETROSPECTIVE"
    help_topic = "historical"

    def __init__(self, idx: int) -> None:
        self.idx = idx

    async def run(self, s: Session) -> Nav:
        items = {h.id: h for h in historical_items()}
        h = items.get(self.idx)
        if h is None:
            return BACK
        lines = [(ln, YELLOW) for ln in wrap(h.title, 74)]
        lines.append((f"{h.date}  -  {h.category.upper()}", LIGHTCYAN))
        lines.append(("", WHITE))
        lines += [(ln, WHITE) for ln in wrap(h.summary, 74)]
        lines.append(("", WHITE))
        lines.append(("RETROSPECTIVE: written in 2026 for this project to summarise a widely", LIGHTGRAY))
        lines.append(("documented event. It is not original 1990 news coverage.", LIGHTGRAY))
        nav = await pager(s, "HISTORICAL NEWS", lines, jump="NEWS")
        return nav if isinstance(nav, Nav) else BACK
