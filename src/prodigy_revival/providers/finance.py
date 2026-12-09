"""Market data.

* Currencies: Frankfurter (European Central Bank reference rates; free, no key). Daily rates.
* Stock quotes: optional, needs a key - Finnhub (free tier) or Alpha Vantage (free tier).
  Without a key the service says quotes are not configured; it never shows invented prices.
  Indices are represented by index-tracking ETFs (SPY, DIA, QQQ) and labelled as such,
  because the free tiers of both providers do not carry index values.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from .base import HttpClient, NotConfigured, ProviderError, Store

SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
INDEX_PROXIES = {"SPY": "S&P 500 (via SPY ETF)", "DIA": "Dow Jones Ind. (via DIA ETF)",
                 "QQQ": "Nasdaq-100 (via QQQ ETF)"}


class FinanceService:
    def __init__(self, http: HttpClient, store: Store, *, provider: str = "none", finnhub_key: str = "",
                 alphavantage_key: str = "", refresh_interval: int = 1200) -> None:
        self.http = http
        self.store = store
        self.provider = provider
        self.finnhub_key = finnhub_key
        self.av_key = alphavantage_key
        self.ttl = refresh_interval

    @property
    def quotes_configured(self) -> bool:
        return (self.provider == "finnhub" and bool(self.finnhub_key)) or (
            self.provider == "alphavantage" and bool(self.av_key))

    @property
    def quote_source(self) -> str:
        return {"finnhub": "Finnhub.io", "alphavantage": "Alpha Vantage"}.get(self.provider, "none")

    async def quote(self, symbol: str, *, force: bool = False):
        symbol = symbol.strip().upper()
        if not SYMBOL_RE.match(symbol):
            raise ProviderError("That is not a valid ticker symbol.")
        if not self.quotes_configured:
            raise NotConfigured("Stock quotes are not configured on this service (see CONFIGURATION.md).")

        async def fetch() -> dict[str, Any]:
            if self.provider == "finnhub":
                r = await self.http.get("https://finnhub.io/api/v1/quote", params={"symbol": symbol},
                                        headers={"X-Finnhub-Token": self.finnhub_key})
                j = r.json()
                if not j or not j.get("t"):
                    raise ProviderError(f"No quote for {symbol}.")
                ts = datetime.fromtimestamp(j["t"], UTC).isoformat()
                return {"symbol": symbol, "price": j["c"], "change": j.get("d"), "pct": j.get("dp"),
                        "high": j.get("h"), "low": j.get("l"), "open": j.get("o"), "prev_close": j.get("pc"),
                        "timestamp": ts, "source": "Finnhub.io",
                        "delay": "Real-time or delayed per your Finnhub plan; US exchanges"}
            r = await self.http.get("https://www.alphavantage.co/query",
                                    params={"function": "GLOBAL_QUOTE", "symbol": symbol, "apikey": self.av_key})
            j = r.json()
            q = j.get("Global Quote") or {}
            if not q:
                note = j.get("Note") or j.get("Information") or f"No quote for {symbol}."
                raise ProviderError(str(note)[:120])
            pct = (q.get("10. change percent") or "").rstrip("%")
            return {"symbol": symbol, "price": float(q["05. price"]), "change": float(q["09. change"]),
                    "pct": float(pct) if pct else None, "high": float(q["03. high"]), "low": float(q["04. low"]),
                    "open": float(q["02. open"]), "prev_close": float(q["08. previous close"]),
                    "timestamp": q.get("07. latest trading day", ""), "source": "Alpha Vantage",
                    "delay": "End-of-day / delayed data (Alpha Vantage free tier)"}

        return await self.store.cached_fetch(f"quote:{self.provider}:{symbol}", "finance", self.ttl, fetch, force=force)

    async def currencies(self, base: str, symbols: list[str], *, force: bool = False):
        base = base.upper()

        async def fetch() -> dict[str, Any]:
            r = await self.http.get("https://api.frankfurter.dev/v1/latest",
                                    params={"base": base, "symbols": ",".join(symbols)})
            j = r.json()
            if "rates" not in j:
                raise ProviderError("no rates returned")
            return {"base": j.get("base", base), "date": j.get("date", ""), "rates": j["rates"],
                    "source": "Frankfurter (European Central Bank reference rates)"}

        return await self.store.cached_fetch(f"fx:{base}:{','.join(symbols)}", "currency", max(self.ttl, 3600), fetch,
                                             force=force)

    async def convert(self, amount: float, frm: str, to: str):
        frm, to = frm.upper(), to.upper()
        if not (re.fullmatch(r"[A-Z]{3}", frm) and re.fullmatch(r"[A-Z]{3}", to)):
            raise ProviderError("Currencies are 3-letter codes such as USD or EUR.")
        if frm == to:
            return amount, ""
        c = await self.currencies(frm, [to])
        rate = c.data["rates"].get(to)
        if rate is None:
            raise ProviderError(f"No rate for {to}.")
        return amount * rate, c.data.get("date", "")


# -- calculators (pure functions, unit-tested) ---------------------------------------------
def loan_payment(principal: float, annual_rate_pct: float, years: float) -> float:
    n = round(years * 12)
    if n <= 0:
        raise ValueError("term must be positive")
    r = annual_rate_pct / 100 / 12
    if r == 0:
        return principal / n
    return principal * r / (1 - (1 + r) ** -n)


def future_value(present: float, monthly: float, annual_rate_pct: float, years: float) -> float:
    n = round(years * 12)
    r = annual_rate_pct / 100 / 12
    if r == 0:
        return present + monthly * n
    return present * (1 + r) ** n + monthly * (((1 + r) ** n - 1) / r)

