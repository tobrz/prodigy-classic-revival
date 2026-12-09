"""Sports scores and schedules from TheSportsDB (https://www.thesportsdb.com).

Coverage depends on the key:
* the public free key ("123") returns a small sample - at most three events per request -
  and no live scores or standings. The service says so on screen.
* a premium key unlocks full daily lists, v2 live scores and league tables.
Scores are only ever shown as returned by the provider; nothing is estimated or invented.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .base import HttpClient, NotConfigured, ProviderError, Store

LEAGUES: dict[str, dict[str, Any]] = {
    "NFL": {"id": 4391, "name": "Pro Football (NFL)", "season": "year"},
    "NBA": {"id": 4387, "name": "Pro Basketball (NBA)", "season": "split"},
    "NHL": {"id": 4380, "name": "Pro Hockey (NHL)", "season": "split"},
    "MLB": {"id": 4424, "name": "Pro Baseball (MLB)", "season": "year"},
    "NCAAF": {"id": 4479, "name": "College Football", "season": "year"},
    "NCAAB": {"id": 4607, "name": "College Basketball", "season": "split"},
    "MLS": {"id": 4346, "name": "Pro Soccer (MLS)", "season": "year"},
}
FINAL = {"FT", "AOT", "AET", "AP", "Match Finished", "Final", "FINAL", "F/OT", "Finished"}
FREE_KEY = "123"


def _int(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def normalise_event(e: dict[str, Any]) -> dict[str, Any]:
    status = (e.get("strStatus") or "").strip()
    hs, as_ = _int(e.get("intHomeScore")), _int(e.get("intAwayScore"))
    if status in FINAL:
        state = "final"
    elif status in ("NS", "Not Started", "", "TBD") and hs is None:
        state = "scheduled"
    elif status in ("Postponed", "PST", "CANC", "Cancelled"):
        state = "postponed"
    else:
        state = "in progress" if hs is not None else "scheduled"
    return {
        "id": e.get("idEvent"), "home": e.get("strHomeTeam") or "", "away": e.get("strAwayTeam") or "",
        "home_score": hs, "away_score": as_, "status": status, "state": state,
        "progress": e.get("strProgress") or "", "timestamp": e.get("strTimestamp") or "",
        "date": e.get("dateEvent") or "", "venue": e.get("strVenue") or "",
    }


class SportsService:
    def __init__(self, http: HttpClient, store: Store, *, api_key: str = FREE_KEY, provider: str = "thesportsdb",
                 leagues: list[str] | None = None, refresh_interval: int = 1800) -> None:
        self.http = http
        self.store = store
        self.key = api_key or FREE_KEY
        self.enabled = provider == "thesportsdb"
        self.leagues = [x for x in (leagues or list(LEAGUES)) if x in LEAGUES]
        self.ttl = refresh_interval

    @property
    def premium(self) -> bool:
        return self.key != FREE_KEY

    @property
    def coverage_note(self) -> str:
        if not self.enabled:
            return "Sports scores are not configured on this service."
        if self.premium:
            return "Scores and schedules from TheSportsDB (premium data)."
        return "SAMPLE ONLY: free TheSportsDB data shows up to 3 games per league per day; no live scores."

    def _v1(self, path: str) -> str:
        return f"https://www.thesportsdb.com/api/v1/json/{self.key}/{path}"

    async def scoreboard(self, league: str, *, force: bool = False, today: date | None = None):
        if not self.enabled:
            raise NotConfigured(self.coverage_note)
        if league not in LEAGUES:
            raise ProviderError("unknown league")
        lid = LEAGUES[league]["id"]
        today = today or date.today()

        async def fetch() -> dict[str, Any]:
            days: dict[str, list[dict[str, Any]] | None] = {}
            errors = 0
            for d in (today - timedelta(days=1), today, today + timedelta(days=1)):
                try:
                    r = await self.http.get(self._v1("eventsday.php"), params={"d": d.isoformat(), "l": lid}, retries=1)
                    days[d.isoformat()] = [normalise_event(e) for e in (r.json().get("events") or [])]
                except (ProviderError, ValueError):
                    days[d.isoformat()] = None  # unknown - never shown as "no games"
                    errors += 1
            live: list[dict[str, Any]] = []
            if self.premium:
                try:
                    r = await self.http.get(f"https://www.thesportsdb.com/api/v2/json/livescore/{lid}",
                                            headers={"X-API-KEY": self.key}, retries=1)
                    live = [normalise_event(e) for e in (r.json().get("livescore") or [])]
                except (ProviderError, ValueError):
                    pass
            if errors == 3:
                raise ProviderError("TheSportsDB did not answer")
            return {"league": league, "days": days, "live": live, "premium": self.premium}

        return await self.store.cached_fetch(f"sports:{league}:{today.isoformat()}", "sports", self.ttl, fetch, force=force)

    async def standings(self, league: str, *, force: bool = False):
        if not self.enabled:
            raise NotConfigured(self.coverage_note)
        info = LEAGUES[league]
        y = date.today().year
        season = str(y) if info["season"] == "year" else (f"{y}-{y + 1}" if date.today().month >= 8 else f"{y - 1}-{y}")

        async def fetch() -> dict[str, Any]:
            r = await self.http.get(self._v1("lookuptable.php"), params={"l": info["id"], "s": season}, retries=1)
            rows = []
            for t in (r.json().get("table") or [])[:40]:
                rows.append({"rank": _int(t.get("intRank")), "team": t.get("strTeam", ""), "w": _int(t.get("intWin")),
                             "l": _int(t.get("intLoss")), "d": _int(t.get("intDraw")), "pts": _int(t.get("intPoints")),
                             "group": t.get("strGroup") or ""})
            return {"league": league, "season": season, "rows": rows}

        return await self.store.cached_fetch(f"standings:{league}:{season}", "sports", self.ttl * 4, fetch, force=force)
