"""Sports: league scoreboards, schedules, standings and headlines."""

from __future__ import annotations

import asyncio
from datetime import date

from ...providers.base import NotConfigured, ProviderError
from ...providers.sports import LEAGUES
from ...term.canvas import LIGHTCYAN, LIGHTGRAY, LIGHTGREEN, LIGHTRED, WHITE, YELLOW
from ..kit import (
    BODY_BG,
    MenuItem,
    MenuState,
    Nav,
    Screen,
    command_for,
    draw_menu,
    menu_key,
    message_box,
    new_frame,
    note,
    pager,
    push,
    read_menu_key,
)
from ..session import Session
from .common import age, fmt_time, parse_iso


async def latest_final(s: Session) -> str | None:
    """One recent final score for Highlights, from cache only (never blocks on the network)."""
    for lg in s.app.sports.leagues:
        e = await s.app.store.get(f"sports:{lg}:{date.today().isoformat()}")
        if e is None:
            continue
        for day in sorted(e.data.get("days", {}), reverse=True):
            for ev in e.data["days"][day] or []:
                if ev["state"] == "final" and ev["home_score"] is not None:
                    return f"{lg}: {ev['away']} {ev['away_score']}, {ev['home']} {ev['home_score']} (final)"
    return None


class SportsMenu(Screen):
    title = "SPORTS"
    jump = "SPORTS"
    help_topic = "sports"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        from .news import Headlines

        while True:
            items = [MenuItem("Sports headlines", ("news", None))]
            for lg in s.app.sports.leagues:
                items.append(MenuItem(f"{LEAGUES[lg]['name']} scores & schedule", ("scores", lg)))
            items.append(MenuItem("League standings", ("standings", None)))
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number")
            f.canvas.text(2, f.top, "THE SPORTS DESK", YELLOW, BODY_BG)
            f.canvas.text(2, f.top + 1, s.app.sports.coverage_note[:76],
                          LIGHTGRAY if s.app.sports.premium else LIGHTRED, BODY_BG)
            per = draw_menu(f, items, self.st, y=3)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                kind, lg = r.value
                if kind == "news":
                    return push(Headlines("sports"))
                if kind == "scores":
                    return push(Scoreboard(lg))
                return push(StandingsMenu())
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


def _line(ev: dict, tz_s: Session) -> tuple[str, int]:
    away, home = ev["away"][:24], ev["home"][:24]
    if ev["state"] in ("final", "in progress") and ev["home_score"] is not None:
        tag = "FINAL" if ev["state"] == "final" else (ev.get("progress") or ev.get("status") or "LIVE")
        return f"{away:<24} {ev['away_score']:>3}   {home:<24} {ev['home_score']:>3}   {tag}"[:76], \
            LIGHTGREEN if ev["state"] == "final" else YELLOW
    if ev["state"] == "postponed":
        return f"{away:<24}  @  {home:<24}  POSTPONED"[:76], LIGHTGRAY
    ts = ev.get("timestamp") or ""
    when = parse_iso(ts + "+00:00" if len(ts) == 19 else ts)  # TheSportsDB timestamps are UTC
    t = fmt_time(tz_s, when, with_date=False) if when else "time TBA"
    return f"{away:<24}  @  {home:<24}  {t}"[:76], WHITE


class Scoreboard(Screen):
    help_topic = "sports"

    def __init__(self, league: str) -> None:
        self.league = league
        self.title = f"{league} SCOREBOARD"
        self.jump = league

    async def run(self, s: Session) -> Nav:
        try:
            c = await asyncio.wait_for(s.app.sports.scoreboard(self.league), 45)
        except NotConfigured as e:
            await message_box(s, "SPORTS", str(e))
            return Nav("back")
        except (ProviderError, TimeoutError) as e:
            await message_box(s, "SPORTS", f"Scores are not available right now. {str(e)[:80]}", error=True)
            return Nav("back")
        d = c.data
        lines: list[tuple[str, int]] = []
        if d.get("live"):
            lines.append(("LIVE NOW", YELLOW))
            lines += [_line(e, s) for e in d["live"]]
            lines.append(("", WHITE))
        today = date.today()
        for day in sorted(d.get("days", {})):
            dd = date.fromisoformat(day)
            label = {-1: "YESTERDAY", 0: "TODAY", 1: "TOMORROW"}.get((dd - today).days, day)
            lines.append((f"{label} - {dd.strftime('%A, %B %d').upper()}", YELLOW))
            evs = d["days"][day]
            if evs is None:
                lines.append(("  Not available right now (the data service did not answer).", LIGHTRED))
                evs = []
            elif not evs:
                lines.append(("  No games listed.", LIGHTGRAY))
            lines += [("  " + t, col) for t, col in (_line(e, s) for e in evs)]
            lines.append(("", WHITE))
        lines.append(("Times are local to this service. " + ("" if d.get("premium") else
                      "Free data tier: a sample of up to 3 games per day."), LIGHTGRAY))
        lines.append((f"Source: TheSportsDB.com - updated {age(c.fetched_at)}" + (" (OLD DATA)" if c.stale else ""),
                      LIGHTRED if c.stale else LIGHTCYAN))
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else Nav("back")


class StandingsMenu(Screen):
    title = "STANDINGS"
    help_topic = "sports"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        items = [MenuItem(LEAGUES[lg]["name"], lg) for lg in s.app.sports.leagues]
        while True:
            f = new_frame(s, self.title, prompt="Choose a league")
            per = draw_menu(f, items, self.st, y=1)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                try:
                    c = await asyncio.wait_for(s.app.sports.standings(r.value), 30)
                except (ProviderError, NotConfigured, TimeoutError) as e:
                    await message_box(s, "STANDINGS", f"Standings are not available. {str(e)[:80]}")
                    continue
                rows = c.data.get("rows") or []
                if not rows:
                    await message_box(s, "STANDINGS", "The sports data provider did not return standings for this "
                                      "league. League tables need a premium TheSportsDB key (see CONFIGURATION.md).")
                    continue
                lines = [(f"{'#':>3}  {'TEAM':<34}{'W':>4}{'L':>4}{'T/D':>5}{'PTS':>5}", YELLOW)]
                group = None
                for row in rows:
                    if row["group"] and row["group"] != group:
                        group = row["group"]
                        lines.append((group.upper(), LIGHTCYAN))
                    lines.append((f"{row['rank'] or '':>3}  {row['team'][:34]:<34}{row['w'] or 0:>4}{row['l'] or 0:>4}"
                                  f"{row['d'] or 0:>5}{row['pts'] if row['pts'] is not None else '':>5}", WHITE))
                lines.append((f"Season {c.data['season']} - Source: TheSportsDB.com, updated {age(c.fetched_at)}", LIGHTCYAN))
                nav = await pager(s, f"{r.value} STANDINGS", lines)
                if isinstance(nav, Nav) and nav.kind != "back":
                    return nav
                continue
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav
