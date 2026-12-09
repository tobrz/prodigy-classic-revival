"""Live weather: US National Weather Service (api.weather.gov) and Open-Meteo.

* US locations use the NWS (public domain, no key; asks for a contact in the User-Agent).
* Other locations, or NWS failures, use Open-Meteo (free for non-commercial use, no key).
* ZIP codes resolve through Zippopotam.us; place names through Open-Meteo geocoding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .base import HttpClient, ProviderError, Store

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
WMO = {
    0: "Clear", 1: "Mainly Clear", 2: "Partly Cloudy", 3: "Overcast", 45: "Fog", 48: "Freezing Fog",
    51: "Light Drizzle", 53: "Drizzle", 55: "Heavy Drizzle", 56: "Freezing Drizzle", 57: "Freezing Drizzle",
    61: "Light Rain", 63: "Rain", 65: "Heavy Rain", 66: "Freezing Rain", 67: "Freezing Rain",
    71: "Light Snow", 73: "Snow", 75: "Heavy Snow", 77: "Snow Grains", 80: "Rain Showers",
    81: "Rain Showers", 82: "Violent Showers", 85: "Snow Showers", 86: "Heavy Snow Showers",
    95: "Thunderstorms", 96: "Thunderstorms, Hail", 99: "Severe Thunderstorms",
}  # fmt: skip


def compass(deg: float | None) -> str:
    if deg is None:
        return "--"
    return COMPASS[int((deg % 360) / 22.5 + 0.5) % 16]


@dataclass
class Location:
    name: str
    lat: float
    lon: float
    country: str  # ISO code, e.g. "US"

    def key(self) -> str:
        return f"{self.lat:.2f},{self.lon:.2f}"

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "lat": self.lat, "lon": self.lon, "country": self.country}


class WeatherService:
    def __init__(self, http: HttpClient, store: Store, *, provider: str = "auto", units: str = "imperial",
                 refresh_interval: int = 1200, nws_agent: str = "") -> None:
        self.http = http
        self.store = store
        self.provider = provider
        self.units = units
        self.ttl = refresh_interval
        self.nws_headers = {"User-Agent": nws_agent, "Accept": "application/geo+json"} if nws_agent else {
            "Accept": "application/geo+json"}

    # -- location lookup ----------------------------------------------------------------------
    async def resolve(self, query: str) -> Location:
        q = query.strip()
        if not q:
            raise ProviderError("Enter a ZIP code or a city name.")
        cached = await self.store.get(f"geo:{q.lower()}")
        if cached is not None:
            return Location(**cached.data)
        if m := re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", q):
            loc = Location(f"{float(m[1]):.2f},{float(m[2]):.2f}", float(m[1]), float(m[2]), "")
        elif re.fullmatch(r"\d{5}", q):
            loc = await self._zip(q)
        else:
            loc = await self._geocode(q)
        await self.store.put(f"geo:{q.lower()}", "geocode", loc.as_dict(), 30 * 86400)
        return loc

    async def _zip(self, z: str) -> Location:
        try:
            r = await self.http.get(f"https://api.zippopotam.us/us/{z}", retries=1)
        except ProviderError as e:
            if "404" in str(e):
                raise ProviderError(f"ZIP code {z} was not found.") from e
            raise
        place = r.json()["places"][0]
        name = f"{place['place name']}, {place['state abbreviation']}"
        return Location(name, float(place["latitude"]), float(place["longitude"]), "US")

    async def _geocode(self, q: str) -> Location:
        name, _, qualifier = (x.strip() for x in q.partition(","))
        r = await self.http.get("https://geocoding-api.open-meteo.com/v1/search",
                                params={"name": name, "count": 10, "language": "en", "format": "json"}, retries=1)
        results = r.json().get("results") or []
        if qualifier:
            ql = qualifier.lower()
            filtered = [x for x in results if ql in (x.get("admin1", "").lower(), x.get("country", "").lower(),
                                                      x.get("country_code", "").lower())
                        or x.get("admin1", "").lower().startswith(ql) or _us_state(ql) == x.get("admin1", "").lower()]
            results = filtered or results
        if not results:
            raise ProviderError(f'No place named "{q}" was found.')
        x = results[0]
        region = x.get("admin1") or x.get("country", "")
        if x.get("country_code") == "US":
            region = _US_ABBR.get(region.lower(), region)
        label = f"{x['name']}, {region}" if region else x["name"]
        return Location(label[:60], float(x["latitude"]), float(x["longitude"]), x.get("country_code", ""))

    # -- forecasts --------------------------------------------------------------------------------
    def _which(self, loc: Location) -> str:
        if self.provider != "auto":
            return self.provider
        return "nws" if loc.country in ("US", "") and 18 < loc.lat < 72 and -180 < loc.lon < -60 else "open-meteo"

    async def report(self, loc: Location, *, force: bool = False) -> tuple[dict[str, Any], bool, str]:
        """(normalised report, stale?, error) - raises ProviderError if nothing is available."""
        which = self._which(loc)
        key = f"wx:{which}:{self.units}:{loc.key()}"

        async def fetch() -> dict[str, Any]:
            if which == "nws":
                try:
                    return await self._nws(loc)
                except ProviderError:
                    if self.provider == "nws":
                        raise
                    return await self._open_meteo(loc)  # automatic fallback
            return await self._open_meteo(loc)

        c = await self.store.cached_fetch(key, "weather", self.ttl, fetch, force=force)
        await self.store.touch(key)
        data = dict(c.data)
        data["location"] = loc.name
        data["_loc"] = loc.as_dict()
        data["_fetched_at"] = c.fetched_at.isoformat()
        return data, c.stale, c.error

    def _t(self, celsius: float | None) -> int | None:
        if celsius is None:
            return None
        return round(celsius * 9 / 5 + 32) if self.units == "imperial" else round(celsius)

    def _speed(self, kmh: float | None) -> int | None:
        if kmh is None:
            return None
        return round(kmh / 1.609344) if self.units == "imperial" else round(kmh)

    @property
    def tu(self) -> str:
        return "F" if self.units == "imperial" else "C"

    @property
    def su(self) -> str:
        return "mph" if self.units == "imperial" else "km/h"

    async def _nws(self, loc: Location) -> dict[str, Any]:
        h = self.nws_headers
        pts = (await self.http.get(f"https://api.weather.gov/points/{loc.lat:.4f},{loc.lon:.4f}", headers=h)).json()
        props = pts["properties"]
        fc = (await self.http.get(props["forecast"], headers=h)).json()["properties"]
        current: dict[str, Any] = {}
        observed_at = None
        station = ""
        try:
            st = (await self.http.get(props["observationStations"], headers=h, retries=1)).json()
            sid = st["features"][0]["properties"]["stationIdentifier"]
            station = f"{sid} {st['features'][0]['properties'].get('name', '')}".strip()
            ob = (await self.http.get(f"https://api.weather.gov/stations/{sid}/observations/latest",
                                      headers=h, retries=1)).json()["properties"]
            observed_at = ob.get("timestamp")
            v = lambda k: (ob.get(k) or {}).get("value")
            precip = v("precipitationLastHour")
            current = {
                "temp": self._t(v("temperature")), "humidity": round(v("relativeHumidity")) if v("relativeHumidity") is not None else None,
                "wind_speed": self._speed(v("windSpeed")), "wind_dir": compass(v("windDirection")),
                "conditions": ob.get("textDescription") or "", "dewpoint": self._t(v("dewpoint")),
                "pressure": round(v("barometricPressure") / 3386.389, 2) if v("barometricPressure") and self.units == "imperial"
                else (round(v("barometricPressure") / 100) if v("barometricPressure") else None),
                "precip_last_hour": (round(precip / 25.4, 2) if self.units == "imperial" else round(precip, 1)) if precip is not None else None,
            }
        except (ProviderError, KeyError, IndexError, TypeError, ValueError):
            current = {}
        periods = []
        for p in fc.get("periods", [])[:8]:
            temp = p.get("temperature")
            if temp is not None and p.get("temperatureUnit") == "F" and self.units == "metric":
                temp = round((temp - 32) * 5 / 9)
            periods.append({
                "name": p.get("name", ""), "temp": temp, "is_day": bool(p.get("isDaytime")),
                "wind": f"{p.get('windDirection', '')} {p.get('windSpeed', '')}".strip(),
                "short": p.get("shortForecast", ""), "detail": p.get("detailedForecast", ""),
                "pop": (p.get("probabilityOfPrecipitation") or {}).get("value"),
            })
        alerts = []
        try:
            al = (await self.http.get("https://api.weather.gov/alerts/active", params={"point": f"{loc.lat:.4f},{loc.lon:.4f}"},
                                      headers=h, retries=1)).json()
            for f in al.get("features", [])[:5]:
                ap = f["properties"]
                alerts.append({"event": ap.get("event", ""), "headline": ap.get("headline", ""),
                               "severity": ap.get("severity", ""), "expires": ap.get("expires") or ap.get("ends"),
                               "description": (ap.get("description") or "")[:1500]})
        except (ProviderError, KeyError, ValueError):
            pass
        return {"provider": "National Weather Service", "provider_key": "nws", "observed_at": observed_at,
                "station": station, "forecast_issued": fc.get("updateTime") or fc.get("generatedAt"),
                "current": current, "periods": periods, "alerts": alerts, "temp_unit": self.tu, "speed_unit": self.su}

    async def _open_meteo(self, loc: Location) -> dict[str, Any]:
        imperial = self.units == "imperial"
        params = {
            "latitude": f"{loc.lat:.4f}", "longitude": f"{loc.lon:.4f}", "timezone": "auto", "forecast_days": 6,
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,weather_code,precipitation,dew_point_2m,surface_pressure",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max,wind_direction_10m_dominant",
            "temperature_unit": "fahrenheit" if imperial else "celsius",
            "wind_speed_unit": "mph" if imperial else "kmh", "precipitation_unit": "inch" if imperial else "mm",
        }
        j = (await self.http.get("https://api.open-meteo.com/v1/forecast", params=params)).json()
        cur = j.get("current") or {}
        r = lambda x: round(x) if isinstance(x, int | float) else None
        current = {
            "temp": r(cur.get("temperature_2m")), "humidity": r(cur.get("relative_humidity_2m")),
            "wind_speed": r(cur.get("wind_speed_10m")), "wind_dir": compass(cur.get("wind_direction_10m")),
            "conditions": WMO.get(cur.get("weather_code"), ""), "dewpoint": r(cur.get("dew_point_2m")),
            "pressure": (round(cur["surface_pressure"] / 33.8639, 2) if imperial else round(cur["surface_pressure"]))
            if cur.get("surface_pressure") else None,
            "precip_last_hour": cur.get("precipitation"),
        }
        d = j.get("daily") or {}
        periods = []
        from datetime import date

        for i, day in enumerate(d.get("time", [])[:6]):
            name = "Today" if i == 0 else date.fromisoformat(day).strftime("%A")
            hi, lo = r(d["temperature_2m_max"][i]), r(d["temperature_2m_min"][i])
            periods.append({
                "name": name, "temp": hi, "low": lo, "is_day": True,
                "wind": f"{compass(d['wind_direction_10m_dominant'][i])} {r(d['wind_speed_10m_max'][i])} {self.su}",
                "short": WMO.get(d["weather_code"][i], ""), "pop": d["precipitation_probability_max"][i],
                "detail": f"{WMO.get(d['weather_code'][i], '')}. High {hi}{self.tu}, low {lo}{self.tu}. "
                          f"Precipitation {d['precipitation_sum'][i]} {'in' if imperial else 'mm'}.",
            })
        tz = j.get("timezone", "")
        observed = cur.get("time")
        if observed and tz:
            observed = f"{observed} {j.get('timezone_abbreviation', tz)}"
        return {"provider": "Open-Meteo.com", "provider_key": "open-meteo", "observed_at": observed,
                "station": "model analysis", "forecast_issued": None, "current": current, "periods": periods,
                "alerts": [], "temp_unit": self.tu, "speed_unit": self.su}


_US_ABBR = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
    "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}  # fmt: skip
_ABBR_US = {v.lower(): k for k, v in _US_ABBR.items()}


def _us_state(q: str) -> str:
    return _ABBR_US.get(q.lower(), q.lower())
