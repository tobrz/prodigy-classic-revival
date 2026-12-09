"""Weather: current conditions, forecasts, alerts, lookups and saved locations."""

from __future__ import annotations

import asyncio

from ...providers.base import ProviderError
from ...providers.weather import Location
from ...term.canvas import BLACK, LIGHTCYAN, LIGHTGRAY, LIGHTGREEN, LIGHTRED, RED, WHITE, YELLOW, wrap
from ..kit import (
    BACK,
    BODY_BG,
    MenuItem,
    MenuState,
    Nav,
    Screen,
    command_for,
    draw_menu,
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
from .common import age, fmt_time, member_location, parse_iso


class WeatherMenu(Screen):
    title = "WEATHER"
    jump = "WEATHER"
    help_topic = "weather"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        while True:
            m = s.member
            saved = list(m.saved_locations or []) if m else []
            items = [MenuItem("Weather for your location", ("mine", None)),
                     MenuItem("Look up a ZIP code or city", ("lookup", None)),
                     MenuItem("Change your preferred location", ("pref", None), enabled=not s.is_guest)]
            for loc in saved[:8]:
                items.append(MenuItem(f"Saved: {loc['name']}", ("saved", loc)))
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number")
            f.canvas.text(2, f.top, "WEATHER CENTER", YELLOW, BODY_BG)
            f.canvas.text(19, f.top, "Live observations and forecasts", LIGHTGRAY, BODY_BG)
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
                kind, loc = r.value
                if kind == "mine":
                    return push(WeatherReport())
                if kind == "saved":
                    return push(WeatherReport(Location(**loc)))
                if kind == "lookup":
                    q = await ask_place(s, "Enter a 5-digit ZIP code or a city (e.g. Paris, France):")
                    if q:
                        try:
                            found = await asyncio.wait_for(s.app.weather.resolve(q), 15)
                        except (ProviderError, TimeoutError) as e:
                            self.st.message = str(e) or "That place could not be found."
                            continue
                        return push(WeatherReport(found))
                if kind == "pref":
                    q = await ask_place(s, "Your new preferred ZIP code or city:")
                    if q:
                        try:
                            found = await asyncio.wait_for(s.app.weather.resolve(q), 15)
                        except (ProviderError, TimeoutError) as e:
                            self.st.message = str(e) or "That place could not be found."
                            continue
                        await s.app.accounts.update(m.id, location_query=q, location_name=found.name,
                                                    location_lat=found.lat, location_lon=found.lon,
                                                    location_country=found.country)
                        m.location_query, m.location_name = q, found.name
                        m.location_lat, m.location_lon, m.location_country = found.lat, found.lon, found.country
                        self.st.message = f"Your location is now {found.name}."
                continue
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


async def ask_place(s: Session, prompt: str) -> str | None:
    def draw():
        f = new_frame(s, "WEATHER LOOKUP", ad=False)
        f.canvas.box(8, 7, 64, 6, BLACK, LIGHTGRAY, double=True, title="LOOKUP")
        f.canvas.text(11, 9, prompt[:58], BLACK, LIGHTGRAY)
        return f

    q = await input_line(s, draw, 11, 10, 40, maxlen=60)
    return q.strip() if q else None


class WeatherReport(Screen):
    title = "WEATHER REPORT"
    jump = "FORECAST"
    help_topic = "weather"

    def __init__(self, loc: Location | None = None) -> None:
        self.loc = loc

    async def run(self, s: Session) -> Nav:
        loc = self.loc or await member_location(s)
        if loc is None:
            await message_box(s, "WEATHER", "Weather information is temporarily unavailable. Please try again later.")
            return BACK
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="F=full forecast  A=alerts  S=save place  R=refresh")
            try:
                rep, stale, err = await asyncio.wait_for(s.app.weather.report(loc), 25)
            except Exception as e:
                await message_box(s, "WEATHER", f"Weather for {loc.name} is not available right now. ({str(e)[:80]})",
                                  error=True)
                return BACK
            c, top = f.canvas, f.top
            cur = rep.get("current") or {}
            tu, su = rep.get("temp_unit", "F"), rep.get("speed_unit", "mph")
            c.text(2, top, f"WEATHER FOR {loc.name.upper()}"[:50], YELLOW, BODY_BG)
            obs = parse_iso(rep.get("observed_at"))
            c.text(2, top + 1, f"Source: {rep.get('provider', '')}"[:40], LIGHTCYAN, BODY_BG)
            c.text(44, top + 1, (f"Observed {fmt_time(s, obs)}" if obs else "Observation time unknown")[:34],
                   LIGHTCYAN, BODY_BG)
            if stale:
                c.text(2, top + 2, "* OLD DATA: the weather service did not answer; showing the last report *"[:76],
                       LIGHTRED, BODY_BG)
            # current conditions panel
            c.box(2, top + 3, 34, 8, YELLOW, BODY_BG, title="NOW")
            temp = f"{cur['temp']}°{tu}" if cur.get("temp") is not None else "--"
            c.text(5, top + 4, temp.ljust(8), WHITE, BODY_BG)
            c.text(14, top + 4, (cur.get("conditions") or "")[:20], LIGHTGREEN, BODY_BG)
            rows = [
                ("Humidity", f"{cur['humidity']}%" if cur.get("humidity") is not None else "--"),
                ("Wind", f"{cur.get('wind_dir', '--')} {cur['wind_speed']} {su}" if cur.get("wind_speed") is not None else "--"),
                ("Dew point", f"{cur['dewpoint']}°{tu}" if cur.get("dewpoint") is not None else "--"),
                ("Pressure", f"{cur['pressure']} {'in' if tu == 'F' else 'hPa'}" if cur.get("pressure") else "--"),
                ("Precip (hr)", f"{cur['precip_last_hour']} {'in' if tu == 'F' else 'mm'}"
                 if cur.get("precip_last_hour") is not None else "--"),
            ]
            for i, (a, b) in enumerate(rows):
                c.text(5, top + 5 + i, f"{a:<12}{b}"[:29], WHITE, BODY_BG)
            # forecast column
            c.text(39, top + 3, "FORECAST", YELLOW, BODY_BG)
            per = rep.get("periods") or []
            for i, p in enumerate(per[:7]):
                t = p.get("temp")
                lo = p.get("low")
                temps = f"{t}°" if lo is None else f"{t}/{lo}°"
                pop = f" {p['pop']}%" if p.get("pop") else ""
                c.text(39, top + 4 + i, f"{p.get('name', '')[:15]:<15} {temps:>7} {p.get('short', '')}"[:39],
                       WHITE if p.get("is_day", True) else LIGHTGRAY, BODY_BG)
                if pop:
                    c.text(78 - len(pop), top + 4 + i, pop, LIGHTCYAN, BODY_BG)
            alerts = rep.get("alerts") or []
            if alerts:
                c.text(2, top + 12, f" WEATHER ALERT: {alerts[0].get('event', '')} - press A "[:76], YELLOW, RED,
                       blink=True)
            else:
                c.text(2, top + 12, "No active weather alerts for this location." if rep.get("provider_key") == "nws"
                       else "Alerts are available for US locations only.", LIGHTGRAY, BODY_BG)
            issued = parse_iso(rep.get("forecast_issued"))
            fetched = parse_iso(rep.get("_fetched_at"))
            footer = (f"Forecast issued {fmt_time(s, issued)}.  " if issued else "") + f"Retrieved {age(fetched)}."
            c.text(2, f.bottom - 1, footer[:76], LIGHTGRAY, BODY_BG)
            if s.mode == "historical":
                c.text(40, f.bottom - 1, "(live data, even in historical mode)", LIGHTGRAY, BODY_BG)
            if err and stale:
                note(f, "Weather service unavailable; showing last report", warn=True)
            await s.present(c)
            k = await s.read_key(300)
            if k is None or k.name in ("notify", "resize"):
                continue
            if k.is_char and k.char.lower() == "f":
                lines: list[tuple[str, int]] = []
                for p in per:
                    lines.append((p.get("name", "").upper(), YELLOW))
                    lines += [(ln, WHITE) for ln in wrap(p.get("detail") or p.get("short", ""), 74)]
                    lines.append(("", WHITE))
                lines.append((f"Source: {rep.get('provider')}", LIGHTCYAN))
                nav = await pager(s, "FORECAST: " + loc.name.upper()[:20], lines, jump="FORECAST")
                if isinstance(nav, Nav) and nav.kind != "back":
                    return nav
                continue
            if k.is_char and k.char.lower() == "a":
                if not alerts:
                    await message_box(s, "ALERTS", "There are no active alerts for this location.")
                    continue
                lines = []
                for a in alerts:
                    lines.append((a.get("event", "").upper(), YELLOW))
                    lines += [(ln, WHITE) for ln in wrap(a.get("headline", ""), 74)]
                    lines += [(ln, LIGHTGRAY) for ln in wrap(a.get("description", ""), 74)]
                    lines.append(("", WHITE))
                lines.append(("Source: National Weather Service", LIGHTCYAN))
                nav = await pager(s, "WEATHER ALERTS", lines, ad=False)
                if isinstance(nav, Nav) and nav.kind != "back":
                    return nav
                continue
            if k.is_char and k.char.lower() == "s":
                if s.is_guest or s.member is None:
                    await message_box(s, "WEATHER", "Members can save places. Sign up with NEW at the sign-on screen.")
                    continue
                saved = list(s.member.saved_locations or [])
                if all(x.get("name") != loc.name for x in saved):
                    saved = ([loc.as_dict()] + saved)[:8]
                    await s.app.accounts.update(s.member.id, saved_locations=saved)
                    s.member.saved_locations = saved
                await message_box(s, "WEATHER", f"{loc.name} is saved in your Weather Center menu.")
                continue
            if k.is_char and k.char.lower() == "r":
                try:
                    await asyncio.wait_for(s.app.weather.report(loc, force=True), 25)
                except Exception:
                    await message_box(s, "WEATHER", "The weather service did not answer. Showing the last report.")
                continue
            if (nav := command_for(k)) is not None:
                return nav
