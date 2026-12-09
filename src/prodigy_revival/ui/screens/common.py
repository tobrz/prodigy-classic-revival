"""Helpers shared by several screens."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime

from ...db.models import utcnow
from ...providers.weather import Location
from ...services.catalog import load
from ..session import Session


def local(s: Session, dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(s.app.tz)


def fmt_time(s: Session, dt: datetime | None, with_date: bool = True) -> str:
    d = local(s, dt)
    if d is None:
        return "never"
    return d.strftime("%m/%d %I:%M%p" if with_date else "%I:%M%p").lower().replace("am", "a").replace("pm", "p")


def age(dt: datetime | None) -> str:
    if dt is None:
        return "never"
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    secs = (utcnow() - dt).total_seconds()
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 86400:
        return f"{int(secs // 3600)} hr ago"
    return f"{int(secs // 86400)} days ago"


def parse_iso(v: str | None) -> datetime | None:
    if not v:
        return None
    for candidate in (v.replace("Z", "+00:00"), v.split(" ")[0]):
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            continue
    return None


async def member_location(s: Session) -> Location | None:
    """The member's saved location, else the service default. Resolved once and remembered."""
    m = s.member
    if m is not None and m.location_lat is not None and m.location_lon is not None:
        return Location(m.location_name or "Your location", m.location_lat, m.location_lon, m.location_country or "")
    q = (m.location_query if m else "") or s.app.settings.default_location
    try:
        loc = await asyncio.wait_for(s.app.weather.resolve(q), 8)
    except Exception:
        if q != s.app.settings.default_location:
            try:
                return await asyncio.wait_for(s.app.weather.resolve(s.app.settings.default_location), 8)
            except Exception:
                return None
        return None
    if m is not None and not s.is_guest and m.location_query:
        await s.app.accounts.update(m.id, location_name=loc.name, location_lat=loc.lat, location_lon=loc.lon,
                                    location_country=loc.country)
        m.location_name, m.location_lat, m.location_lon, m.location_country = loc.name, loc.lat, loc.lon, loc.country
    return loc


@dataclass
class HistItem:
    id: int
    date: str
    category: str
    title: str
    summary: str


def historical_items(category: str | None = None) -> list[HistItem]:
    out = []
    for i, x in enumerate(load("historical.yaml").get("retrospective", [])):
        if category and x["category"] != category:
            continue
        out.append(HistItem(i, x["date"], x["category"], x["title"], x["summary"]))
    return sorted(out, key=lambda h: h.date, reverse=True)


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"
