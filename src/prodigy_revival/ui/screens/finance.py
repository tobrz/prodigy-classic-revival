"""Markets: quotes, watchlists, currency rates and financial calculators."""

from __future__ import annotations

import asyncio

from ...providers.base import NotConfigured, ProviderError
from ...providers.finance import INDEX_PROXIES, SYMBOL_RE, future_value, loan_payment
from ...term.canvas import BLACK, LIGHTCYAN, LIGHTGRAY, LIGHTGREEN, LIGHTRED, WHITE, YELLOW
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
from .common import age, parse_iso


async def highlight_line(s: Session) -> str:
    fin = s.app.finance
    st = s.app.settings
    if fin.quotes_configured:
        e = await s.app.store.get(f"quote:{fin.provider}:SPY")
        if e is not None:
            q = e.data
            sign = "+" if (q.get("change") or 0) >= 0 else ""
            return f"S&P 500 via SPY ETF: {q['price']:.2f} {sign}{q.get('change') or 0:.2f} ({sign}{q.get('pct') or 0:.2f}%) - {fin.quote_source}"
    e = await s.app.store.get(f"fx:{st.currency_base}:{','.join(st.currency_list)}")
    if e is not None:
        rates = e.data.get("rates", {})
        parts = [f"{k} {v:.4g}" for k, v in list(rates.items())[:4]]
        return f"1 {e.data.get('base', 'USD')} = " + "  ".join(parts) + f"  (ECB, {e.data.get('date', '')})"
    return "Currency rates and financial calculators."


def _quote_lines(q: dict, stale: bool, fetched) -> list[tuple[str, int]]:
    chg = q.get("change") or 0
    color = LIGHTGREEN if chg >= 0 else LIGHTRED
    sign = "+" if chg >= 0 else ""
    name = INDEX_PROXIES.get(q["symbol"], "")
    lines = [(f"{q['symbol']}  {name}", YELLOW),
             (f"Last      {q['price']:>12,.2f}", WHITE),
             (f"Change    {sign}{chg:>11,.2f}   ({sign}{q.get('pct') or 0:.2f}%)", color),
             (f"Open      {q.get('open') or 0:>12,.2f}", WHITE),
             (f"High      {q.get('high') or 0:>12,.2f}", WHITE),
             (f"Low       {q.get('low') or 0:>12,.2f}", WHITE),
             (f"Prev close{q.get('prev_close') or 0:>12,.2f}", WHITE), ("", WHITE)]
    ts = parse_iso(q.get("timestamp"))
    lines.append((f"Quote time: {ts.strftime('%Y-%m-%d %H:%M UTC') if ts and ts.hour else q.get('timestamp', '')}", LIGHTCYAN))
    lines.append((f"Source: {q.get('source')}. {q.get('delay', '')}", LIGHTCYAN))
    lines.append(("NOT a real-time quote unless your data plan says so. Not investment advice.", LIGHTGRAY))
    if stale:
        lines.append((f"* OLD DATA - provider unavailable; retrieved {age(fetched)} *", LIGHTRED))
    return lines


class FinanceMenu(Screen):
    title = "MARKETS & FINANCE"
    jump = "MARKETS"
    help_topic = "finance"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        from .news import Headlines

        fin = s.app.finance
        while True:
            items = [
                MenuItem("Market overview", "overview", enabled=True),
                MenuItem("Look up a stock quote", "quote"),
                MenuItem("Your watchlist", "watch", enabled=not s.is_guest),
                MenuItem("Currency exchange rates", "fx"),
                MenuItem("Business headlines", "news"),
                MenuItem("Financial calculators", "calc"),
            ]
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number")
            f.canvas.text(2, f.top, "THE MONEY DESK", YELLOW, BODY_BG)
            q = f"Stock quotes: {fin.quote_source}" if fin.quotes_configured else \
                "Stock quotes: not configured on this service (currency rates are live)"
            f.canvas.text(2, f.top + 1, q[:76], LIGHTGRAY if fin.quotes_configured else LIGHTRED, BODY_BG)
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
                return push({"overview": MarketOverview, "quote": QuoteLookup, "watch": Watchlist,
                             "fx": Currencies, "calc": Calculators}.get(r.value, lambda: Headlines("business"))())
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class MarketOverview(Screen):
    title = "MARKET OVERVIEW"
    jump = "MARKETS"
    help_topic = "finance"

    async def run(self, s: Session) -> Nav:
        fin = s.app.finance
        lines: list[tuple[str, int]] = []
        if fin.quotes_configured:
            lines.append(("MAJOR MARKET MEASURES (index-tracking ETFs)", YELLOW))
            for sym in ("SPY", "DIA", "QQQ"):
                try:
                    c = await asyncio.wait_for(fin.quote(sym), 20)
                    q = c.data
                    chg = q.get("change") or 0
                    sign = "+" if chg >= 0 else ""
                    lines.append((f"{INDEX_PROXIES[sym]:<30}{q['price']:>10,.2f}  {sign}{chg:,.2f} ({sign}{q.get('pct') or 0:.2f}%)"
                                  + ("  OLD" if c.stale else ""), LIGHTGREEN if chg >= 0 else LIGHTRED))
                except (ProviderError, NotConfigured, TimeoutError) as e:
                    lines.append((f"{INDEX_PROXIES[sym]:<30} unavailable ({str(e)[:30]})", LIGHTGRAY))
            lines.append((f"Source: {fin.quote_source}. Quotes may be delayed; see each quote's time.", LIGHTCYAN))
        else:
            lines += [("STOCK QUOTES ARE NOT CONFIGURED", YELLOW),
                      ("This service has no market data key, so it shows no stock prices", WHITE),
                      ("rather than inventing them. The operator can add a free Finnhub or", WHITE),
                      ("Alpha Vantage key (see CONFIGURATION.md).", WHITE)]
        lines.append(("", WHITE))
        st = s.app.settings
        try:
            c = await asyncio.wait_for(fin.currencies(st.currency_base, st.currency_list), 20)
            lines.append((f"CURRENCIES - 1 {c.data['base']} buys:", YELLOW))
            for k, v in c.data["rates"].items():
                lines.append((f"   {k}  {v:>12,.4f}", WHITE))
            lines.append((f"{c.data['source']}, rates of {c.data['date']}" + (" (OLD DATA)" if c.stale else ""), LIGHTCYAN))
        except (ProviderError, TimeoutError) as e:
            lines.append((f"Currency rates unavailable: {str(e)[:60]}", LIGHTRED))
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK


async def ask(s: Session, title: str, prompt: str, *, upper: bool = False, maxlen: int = 20) -> str | None:
    def draw():
        f = new_frame(s, title, ad=False)
        f.canvas.box(10, 7, 60, 6, BLACK, LIGHTGRAY, double=True, title=title[:30])
        f.canvas.text(13, 9, prompt[:54], BLACK, LIGHTGRAY)
        return f

    v = await input_line(s, draw, 13, 10, 24, upper=upper, maxlen=maxlen)
    return v.strip() if v else None


class QuoteLookup(Screen):
    title = "STOCK QUOTE"
    jump = "QUOTE"
    help_topic = "finance"

    async def run(self, s: Session) -> Nav:
        if not s.app.finance.quotes_configured:
            await message_box(s, "QUOTES", "Stock quotes are not configured on this service. No prices are shown "
                              "rather than invented ones. (Operators: see CONFIGURATION.md.)")
            return BACK
        sym = await ask(s, "STOCK QUOTE", "Ticker symbol (e.g. IBM):", upper=True, maxlen=10)
        if not sym:
            return BACK
        try:
            c = await asyncio.wait_for(s.app.finance.quote(sym), 20)
        except (ProviderError, NotConfigured, TimeoutError) as e:
            await message_box(s, "QUOTES", str(e) or "The quote service did not answer.", error=True)
            return BACK
        lines = _quote_lines(c.data, c.stale, c.fetched_at)
        extra = {"w": "watch"} if not s.is_guest else None
        r = await pager(s, f"QUOTE: {sym}", lines, jump="QUOTE", extra_keys=extra,
                        prompt="W=add to watchlist  B=back" if extra else "")
        if r == "watch" and s.member:
            wl = list(s.member.watchlist or [])
            if sym not in wl:
                wl = (wl + [sym])[-20:]
                await s.app.accounts.update(s.member.id, watchlist=wl)
                s.member.watchlist = wl
            await message_box(s, "WATCHLIST", f"{sym} is on your watchlist.")
            return BACK
        return r if isinstance(r, Nav) else BACK


class Watchlist(Screen):
    title = "YOUR WATCHLIST"
    jump = "WATCHLIST"
    help_topic = "finance"

    async def run(self, s: Session) -> Nav:
        if s.is_guest or s.member is None:
            await message_box(s, "WATCHLIST", "Watchlists are for members. Type NEW at sign-on to join.")
            return BACK
        while True:
            wl = list(s.member.watchlist or [])
            lines: list[tuple[str, int]] = []
            if not s.app.finance.quotes_configured:
                lines.append(("Stock quotes are not configured on this service.", LIGHTRED))
            if not wl:
                lines.append(("Your watchlist is empty. Press A to add a symbol.", WHITE))
            for sym in wl:
                if not s.app.finance.quotes_configured:
                    lines.append((f"{sym:<8}  (no quote source)", LIGHTGRAY))
                    continue
                try:
                    c = await asyncio.wait_for(s.app.finance.quote(sym), 20)
                    q = c.data
                    chg = q.get("change") or 0
                    sign = "+" if chg >= 0 else ""
                    lines.append((f"{sym:<8}{q['price']:>12,.2f}  {sign}{chg:,.2f}  ({sign}{q.get('pct') or 0:.2f}%)"
                                  + ("  OLD" if c.stale else ""), LIGHTGREEN if chg >= 0 else LIGHTRED))
                except (ProviderError, NotConfigured, TimeoutError):
                    lines.append((f"{sym:<8}  unavailable", LIGHTGRAY))
            if s.app.finance.quotes_configured:
                lines.append(("", WHITE))
                lines.append((f"Source: {s.app.finance.quote_source}. Delayed data unless your plan says otherwise.", LIGHTCYAN))
            r = await pager(s, self.title, lines, jump=self.jump, extra_keys={"a": "add", "r": "remove"},
                            prompt="A=add symbol  R=remove symbol  B=back")
            if r == "add":
                sym = await ask(s, "WATCHLIST", "Symbol to add:", upper=True, maxlen=10)
                if sym and SYMBOL_RE.match(sym) and sym not in wl:
                    wl = (wl + [sym])[-20:]
            elif r == "remove":
                sym = await ask(s, "WATCHLIST", "Symbol to remove:", upper=True, maxlen=10)
                if sym in wl:
                    wl.remove(sym)
            else:
                return r if isinstance(r, Nav) else BACK
            await s.app.accounts.update(s.member.id, watchlist=wl)
            s.member.watchlist = wl


class Currencies(Screen):
    title = "CURRENCY EXCHANGE"
    jump = "CURRENCY"
    help_topic = "finance"

    async def run(self, s: Session) -> Nav:
        st = s.app.settings
        while True:
            try:
                c = await asyncio.wait_for(s.app.finance.currencies(st.currency_base, st.currency_list), 20)
            except (ProviderError, TimeoutError) as e:
                await message_box(s, "CURRENCY", f"Exchange rates are unavailable right now. {str(e)[:60]}", error=True)
                return BACK
            lines = [(f"ONE {c.data['base']} BUYS:", YELLOW)]
            for k, v in c.data["rates"].items():
                lines.append((f"   {k}   {v:>14,.4f}          1 {k} = {1 / v:,.4f} {c.data['base']}", WHITE))
            lines += [("", WHITE), (f"Reference rates of {c.data['date']} from {c.data['source']}.", LIGHTCYAN),
                      ("Rates are published once per working day; they are not live trading prices.", LIGHTGRAY)]
            if c.stale:
                lines.append(("* OLD DATA - the rate service is not answering *", LIGHTRED))
            r = await pager(s, self.title, lines, jump=self.jump, extra_keys={"c": "convert"},
                            prompt="C=convert an amount   B=back")
            if r != "convert":
                return r if isinstance(r, Nav) else BACK
            spec = await ask(s, "CONVERT", "Amount and currencies, e.g. 100 USD EUR:", upper=True, maxlen=30)
            if not spec:
                continue
            try:
                amt, frm, to = spec.replace(",", "").split()
                value, day = await asyncio.wait_for(s.app.finance.convert(float(amt), frm, to), 20)
                await message_box(s, "CONVERT", f"{float(amt):,.2f} {frm} = {value:,.2f} {to}  (ECB reference rate, {day})")
            except (ValueError, ProviderError, TimeoutError) as e:
                await message_box(s, "CONVERT", f"Please enter something like: 100 USD EUR.  {str(e)[:60]}")


class Calculators(Screen):
    title = "FINANCIAL CALCULATORS"
    jump = "CALC"
    help_topic = "finance"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        items = [MenuItem("Loan / mortgage payment", "loan"), MenuItem("Savings growth", "save"),
                 MenuItem("Currency converter", "fx")]
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a calculator")
            per = draw_menu(f, items, self.st, y=1)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                if r.value == "fx":
                    return push(Currencies())
                try:
                    if r.value == "loan":
                        p = float((await ask(s, "LOAN", "Amount borrowed ($):") or "x").replace(",", "").replace("$", ""))
                        rate = float((await ask(s, "LOAN", "Annual interest rate (%):") or "x").rstrip("%"))
                        yrs = float(await ask(s, "LOAN", "Term in years:") or "x")
                        pay = loan_payment(p, rate, yrs)
                        await message_box(s, "LOAN PAYMENT", f"Borrowing ${p:,.2f} at {rate:.3f}% for {yrs:g} years: "
                                          f"monthly payment ${pay:,.2f}; total paid ${pay * round(yrs * 12):,.2f}.")
                    else:
                        p = float((await ask(s, "SAVINGS", "Starting balance ($):") or "x").replace(",", "").replace("$", ""))
                        mo = float((await ask(s, "SAVINGS", "Monthly deposit ($):") or "x").replace(",", "").replace("$", ""))
                        rate = float((await ask(s, "SAVINGS", "Annual interest rate (%):") or "x").rstrip("%"))
                        yrs = float(await ask(s, "SAVINGS", "Years:") or "x")
                        fv = future_value(p, mo, rate, yrs)
                        await message_box(s, "SAVINGS GROWTH", f"After {yrs:g} years: ${fv:,.2f} "
                                          f"(you deposited ${p + mo * round(yrs * 12):,.2f}).")
                except (ValueError, ZeroDivisionError, OverflowError):
                    self.st.message = "Please enter plain numbers, e.g. 150000 or 6.5"
                continue
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav
            if self.st.message:
                note(f, self.st.message, warn=True)
