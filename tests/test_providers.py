"""Data providers against mocked HTTP APIs (never the live services)."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest

from conftest import make_settings
from prodigy_revival.app import App
from prodigy_revival.db.models import CacheEntry, utcnow
from prodigy_revival.providers.base import NotConfigured, ProviderError
from prodigy_revival.providers.news import clean_html, parse_feed
from prodigy_revival.providers.sports import normalise_event
from prodigy_revival.providers.weather import Location, compass

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Sample Wire</title>
<item><title>Council approves new library hours</title><link>https://example.org/a?utm=1</link>
<description>&lt;p&gt;The council voted &lt;b&gt;7-2&lt;/b&gt; on Tuesday.&lt;/p&gt;</description>
<pubDate>Tue, 08 Dec 2026 15:00:00 GMT</pubDate></item>
<item><title>Local team wins opener</title><link>https://example.org/b</link>
<description>A close game.</description><pubDate>Tue, 08 Dec 2026 16:00:00 GMT</pubDate></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Atom Desk</title>
<entry><title>Council approves new library hours</title><link href="https://other.example/x"/>
<updated>2026-12-08T17:00:00Z</updated><summary>Same story, different outlet.</summary></entry>
<entry><title>Telescope spots distant comet</title><link href="https://other.example/y"/>
<updated>2026-12-08T18:00:00Z</updated><summary>Astronomers report.</summary></entry></feed>"""


class Router:
    """A tiny programmable fake for external APIs; counts calls per host."""

    def __init__(self) -> None:
        self.routes: dict[str, object] = {}
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        for prefix, resp in self.routes.items():
            if url.startswith(prefix):
                r = resp(request) if callable(resp) else resp
                return r if isinstance(r, httpx.Response) else httpx.Response(200, json=r)
        return httpx.Response(404, text="no route")


@pytest.fixture
async def rapp(tmp_path):
    router = Router()
    a = App(make_settings(tmp_path), transport=httpx.MockTransport(router))
    a.http.min_interval = 0
    a.http.host_interval = {}
    a.http.backoff = 0
    await a.startup(run_jobs=False)
    a.router = router
    yield a
    await a.shutdown()


def test_clean_html_and_parse():
    assert clean_html("<p>A &amp; B</p>  <br>c") == "A & B c"
    items = parse_feed(RSS)
    assert [i.title for i in items] == ["Council approves new library hours", "Local team wins opener"]
    assert items[0].summary == "The council voted 7-2 on Tuesday."
    assert items[0].url == "https://example.org/a?utm=1"
    with pytest.raises(ValueError):
        parse_feed(b"this is not a feed")


async def test_news_ingest_dedupe_health_and_failure(rapp):
    from prodigy_revival.db.models import FeedSource

    async with rapp.db.tx() as s:
        for f in (await s.execute(__import__("sqlalchemy").select(FeedSource))).scalars():
            await s.delete(f)
    one = await rapp.news.add_source("Sample Wire", "https://feeds.example/rss", "national")
    two = await rapp.news.add_source("Atom Desk", "https://atom.example/feed", "national")
    rapp.router.routes["https://feeds.example/rss"] = httpx.Response(200, content=RSS)
    rapp.router.routes["https://atom.example/feed"] = httpx.Response(200, content=ATOM)
    res = await rapp.news.refresh_all()
    assert res == {"Sample Wire": 2, "Atom Desk": 1} or res == {"Atom Desk": 2, "Sample Wire": 1}
    heads = await rapp.news.headlines("national")
    assert len(heads) == 3  # the duplicate headline from the second source was dropped
    assert {h.source for h in heads} == {"Sample Wire", "Atom Desk"}
    assert all(h.url.startswith("https://") for h in heads)
    # running again adds nothing (dedupe by link)
    assert sum((await rapp.news.refresh_all()).values()) == 0
    last, stale, n = await rapp.news.category_status("national")
    assert last is not None and not stale and n == 2
    # feed goes down: stories remain, error recorded, nothing crashes
    rapp.router.routes["https://feeds.example/rss"] = httpx.Response(500)
    rapp.router.routes["https://atom.example/feed"] = httpx.Response(500)
    res = await rapp.news.refresh_all()
    assert set(res.values()) == {-1}
    assert len(await rapp.news.headlines("national")) == 3
    src = {f.id: f for f in await rapp.news.sources()}
    assert src[one.id].fail_count == 1 and "500" in src[one.id].last_error
    assert src[two.id].last_ok_at is not None
    health = {h.name: h for h in await rapp.store.health()}
    assert health["news"].consecutive_failures == 1


async def test_news_retention(rapp):
    from prodigy_revival.db.models import NewsItem

    async with rapp.db.tx() as s:
        s.add(NewsItem(uid="old", source="x", category="world", title="Old", published_at=utcnow() - timedelta(days=30)))
    assert await rapp.news.purge() == 1


NWS_POINTS = {"properties": {"forecast": "https://api.weather.gov/gridpoints/MKX/1,2/forecast",
                             "observationStations": "https://api.weather.gov/gridpoints/MKX/1,2/stations"}}
NWS_FORECAST = {"properties": {"updateTime": "2026-12-09T10:00:00+00:00", "periods": [
    {"name": "Today", "temperature": 34, "temperatureUnit": "F", "isDaytime": True, "windSpeed": "10 mph",
     "windDirection": "NW", "shortForecast": "Sunny", "detailedForecast": "Sunny, high near 34.",
     "probabilityOfPrecipitation": {"value": 0}},
    {"name": "Tonight", "temperature": 20, "temperatureUnit": "F", "isDaytime": False, "windSpeed": "5 mph",
     "windDirection": "W", "shortForecast": "Clear", "detailedForecast": "Clear, low around 20.",
     "probabilityOfPrecipitation": {"value": None}}]}}
NWS_STATIONS = {"features": [{"properties": {"stationIdentifier": "KMSN", "name": "Madison Airport"}}]}
NWS_OBS = {"properties": {"timestamp": "2026-12-09T15:53:00+00:00", "textDescription": "Fair",
                          "temperature": {"value": 0.0}, "relativeHumidity": {"value": 64.5},
                          "windSpeed": {"value": 16.09}, "windDirection": {"value": 290},
                          "dewpoint": {"value": -6.0}, "barometricPressure": {"value": 101900},
                          "precipitationLastHour": {"value": None}}}
NWS_ALERTS = {"features": [{"properties": {"event": "Winter Weather Advisory", "headline": "Snow tonight",
                                           "severity": "Moderate", "expires": "2026-12-10T12:00:00+00:00",
                                           "description": "Two to four inches."}}]}
OPEN_METEO = {"timezone": "Europe/Paris", "timezone_abbreviation": "CET",
              "current": {"time": "2026-12-09T12:00", "temperature_2m": 51.8, "relative_humidity_2m": 82,
                          "wind_speed_10m": 8.1, "wind_direction_10m": 270, "weather_code": 3, "precipitation": 0.0,
                          "dew_point_2m": 46.6, "surface_pressure": 1019.6},
              "daily": {"time": ["2026-12-09", "2026-12-10"], "weather_code": [61, 80],
                        "temperature_2m_max": [54.2, 54.0], "temperature_2m_min": [38.1, 50.2],
                        "precipitation_probability_max": [33, 88], "precipitation_sum": [0.1, 0.4],
                        "wind_speed_10m_max": [12.0, 15.0], "wind_direction_10m_dominant": [250, 260]}}


def route_nws(router: Router) -> None:
    router.routes["https://api.weather.gov/points/"] = NWS_POINTS
    router.routes["https://api.weather.gov/gridpoints/MKX/1,2/forecast"] = NWS_FORECAST
    router.routes["https://api.weather.gov/gridpoints/MKX/1,2/stations"] = NWS_STATIONS
    router.routes["https://api.weather.gov/stations/KMSN/observations/latest"] = NWS_OBS
    router.routes["https://api.weather.gov/alerts/active"] = NWS_ALERTS


async def test_weather_zip_lookup_and_nws(rapp):
    rapp.router.routes["https://api.zippopotam.us/us/53703"] = {"places": [
        {"place name": "Madison", "state abbreviation": "WI", "latitude": "43.0775", "longitude": "-89.3831"}]}
    route_nws(rapp.router)
    loc = await rapp.weather.resolve("53703")
    assert loc.name == "Madison, WI" and loc.country == "US"
    rep, stale, _ = await rapp.weather.report(loc)
    assert not stale
    assert rep["provider"] == "National Weather Service"
    assert rep["current"]["temp"] == 32 and rep["current"]["humidity"] == 64  # 0 C -> 32 F
    assert rep["current"]["wind_speed"] == 10 and rep["current"]["wind_dir"] == "WNW"
    assert rep["periods"][0]["name"] == "Today" and rep["alerts"][0]["event"] == "Winter Weather Advisory"
    # resolved locations are cached: no second ZIP lookup
    n = len(rapp.router.calls)
    await rapp.weather.resolve("53703")
    assert len(rapp.router.calls) == n


async def test_weather_international_open_meteo_and_geocode(rapp):
    rapp.router.routes["https://geocoding-api.open-meteo.com/"] = {"results": [
        {"name": "Paris", "latitude": 48.85, "longitude": 2.35, "country_code": "FR", "country": "France",
         "admin1": "Ile-de-France"}]}
    rapp.router.routes["https://api.open-meteo.com/v1/forecast"] = OPEN_METEO
    loc = await rapp.weather.resolve("Paris, France")
    assert loc.country == "FR"
    rep, _, _ = await rapp.weather.report(loc)
    assert rep["provider"] == "Open-Meteo.com"
    assert rep["current"]["temp"] == 52 and rep["current"]["conditions"] == "Overcast"
    assert rep["periods"][1]["short"] == "Rain Showers" and rep["periods"][1]["pop"] == 88


async def test_weather_falls_back_and_serves_stale_cache(rapp):
    loc = Location("Madison, WI", 43.07, -89.38, "US")
    # NWS down -> automatic Open-Meteo fallback
    rapp.router.routes["https://api.weather.gov/"] = httpx.Response(503)
    rapp.router.routes["https://api.open-meteo.com/v1/forecast"] = OPEN_METEO
    rep, stale, _ = await rapp.weather.report(loc)
    assert rep["provider"] == "Open-Meteo.com" and not stale
    # everything down + cache expired -> last report, flagged stale
    rapp.router.routes["https://api.open-meteo.com/v1/forecast"] = httpx.Response(503)
    async with rapp.db.tx() as s:
        for e in (await s.execute(__import__("sqlalchemy").select(CacheEntry))).scalars():
            e.expires_at = utcnow() - timedelta(minutes=1)
    rep2, stale2, err = await rapp.weather.report(loc)
    assert stale2 and err and rep2["current"]["temp"] == rep["current"]["temp"]
    # nothing cached at all -> clear error, not invented data
    with pytest.raises(ProviderError):
        await rapp.weather.report(Location("Nowhere", 10.0, 10.0, "XX"))


def test_compass():
    assert compass(0) == "N" and compass(95) == "E" and compass(350) == "N" and compass(None) == "--"


async def test_sports_normalise_and_scoreboard(rapp):
    ev = normalise_event({"idEvent": "1", "strHomeTeam": "Home", "strAwayTeam": "Away", "intHomeScore": "101",
                          "intAwayScore": "99", "strStatus": "FT", "strTimestamp": "2026-12-08T01:00:00"})
    assert ev["state"] == "final" and ev["home_score"] == 101
    assert normalise_event({"strStatus": "NS"})["state"] == "scheduled"

    def sportsdb(request: httpx.Request):
        if request.url.params.get("d", "").endswith("-01"):
            return httpx.Response(429)
        return {"events": [{"idEvent": "9", "strHomeTeam": "Home", "strAwayTeam": "Away", "intHomeScore": "3",
                            "intAwayScore": "2", "strStatus": "FT", "strTimestamp": "2026-12-08T01:00:00"}]}

    rapp.router.routes["https://www.thesportsdb.com/api/v1/json/123/eventsday.php"] = sportsdb
    from datetime import date

    c = await rapp.sports.scoreboard("NHL", today=date(2026, 12, 2))
    days = c.data["days"]
    assert days["2026-12-01"] is None  # failed day is unknown, NOT "no games"
    assert days["2026-12-02"][0]["home_score"] == 3
    assert not rapp.sports.premium and "SAMPLE" in rapp.sports.coverage_note
    with pytest.raises(ProviderError):
        await rapp.sports.scoreboard("XFL")


async def test_finance_not_configured_and_currencies(rapp):
    with pytest.raises(NotConfigured):
        await rapp.finance.quote("IBM")
    rapp.router.routes["https://api.frankfurter.dev/v1/latest"] = {"base": "USD", "date": "2026-12-09",
                                                                   "rates": {"EUR": 0.9, "JPY": 150.0}}
    c = await rapp.finance.currencies("USD", ["EUR", "JPY"])
    assert c.data["rates"]["EUR"] == 0.9 and "European Central Bank" in c.data["source"]
    value, day = await rapp.finance.convert(100, "USD", "EUR")
    assert round(value, 2) == 90.0 and day == "2026-12-09"


async def test_finance_finnhub_quote(rapp):
    rapp.finance.provider = "finnhub"
    rapp.finance.finnhub_key = "test-key"

    def fh(request: httpx.Request):
        assert request.headers["X-Finnhub-Token"] == "test-key"  # key sent in a header, not the URL
        return {"c": 150.25, "d": -1.5, "dp": -0.99, "h": 152, "l": 149, "o": 151, "pc": 151.75, "t": 1765300000}

    rapp.router.routes["https://finnhub.io/api/v1/quote"] = fh
    c = await rapp.finance.quote("ibm")
    assert c.data["symbol"] == "IBM" and c.data["price"] == 150.25 and c.data["source"] == "Finnhub.io"
    assert not any("test-key" in u for u in rapp.router.calls)
    with pytest.raises(ProviderError):
        await rapp.finance.quote("not a symbol!")


def test_calculators():
    from prodigy_revival.providers.finance import future_value, loan_payment

    assert round(loan_payment(100000, 6, 30), 2) == 599.55
    assert loan_payment(1200, 0, 1) == 100
    assert round(future_value(1000, 100, 5, 10), 2) == 17175.24


async def test_http_retries_then_succeeds(rapp):
    attempts = {"n": 0}

    def flaky(request):
        attempts["n"] += 1
        return httpx.Response(500) if attempts["n"] < 2 else {"ok": True}

    rapp.router.routes["https://flaky.example/"] = flaky
    r = await rapp.http.get("https://flaky.example/x")
    assert r.json() == {"ok": True} and attempts["n"] == 2


async def test_cache_expiry_and_purge(rapp):
    calls = {"n": 0}

    async def fetch():
        calls["n"] += 1
        return {"v": calls["n"]}

    a = await rapp.store.cached_fetch("k", "test", 60, fetch)
    b = await rapp.store.cached_fetch("k", "test", 60, fetch)
    assert a.data == b.data == {"v": 1} and calls["n"] == 1
    async with rapp.db.tx() as s:
        (await s.get(CacheEntry, "k")).expires_at = utcnow() - timedelta(days=5)
    c = await rapp.store.cached_fetch("k", "test", 60, fetch)
    assert c.data == {"v": 2}
    async with rapp.db.tx() as s:
        (await s.get(CacheEntry, "k")).expires_at = utcnow() - timedelta(days=5)
    assert await rapp.store.purge(timedelta(days=3)) == 1
