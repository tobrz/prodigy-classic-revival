"""Screenshots of the graphical browser client for the documentation.

Two halves, so the browser can run in its own container:

    uv run python scripts/web_screenshots.py serve [port]      # demo service with sample data
    python scripts/web_screenshots.py shoot URL OUTDIR          # needs `playwright` (+ chromium)

`serve` starts a throwaway service in a temporary directory. News comes from the same small
sample feed as the terminal screenshots (no third-party article text is redistributed);
weather, sports and currency rates are live from the free providers. Members, mail and
board posts are fictional.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MEMBER_PW = "screenshot-pass-1"


async def serve(port: int) -> None:
    import email.utils
    import tempfile

    import httpx
    from sqlalchemy import select

    sys.path.insert(0, str(ROOT / "scripts"))
    from screenshots import SAMPLE_FEED

    from prodigy_revival.app import App
    from prodigy_revival.config import Settings
    from prodigy_revival.db.models import FeedSource
    from prodigy_revival.web.server import WebServer

    real = httpx.AsyncHTTPTransport(retries=1)
    feed = SAMPLE_FEED.format(d=email.utils.formatdate(usegmt=True)).encode()

    class Mixed(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == "sample-feed.invalid":
                return httpx.Response(200, content=feed)
            return await real.handle_async_request(request)

    st = Settings(_env_file=None, data_dir=Path(tempfile.mkdtemp()), bind_host="127.0.0.1", web_port=port,
                  enable_ssh=False, log_level="WARNING", log_format="text", default_location="53703",
                  sports_leagues="NFL,NBA,NHL")
    app = App(st, transport=Mixed())
    await app.startup(run_jobs=False)
    async with app.db.tx() as s:
        for f in (await s.execute(select(FeedSource))).scalars():
            await s.delete(f)
    await app.news.add_source("Sample Wire", "https://sample-feed.invalid/rss", "national")
    await app.news.refresh_all()
    await app.refresh_weather()
    await app.refresh_sports()
    await app.refresh_finance()
    pat = await app.accounts.register("Pat Morgan", MEMBER_PW, member_id="PATM12A")
    lee = await app.accounts.register("Lee Chang", "screenshot-pass-2")
    board = next(b for b, *_ in await app.boards.boards() if "Vintage" in b.name)
    t = await app.boards.new_topic(lee, board.id, "Found my old 2400 baud modem!",
                                   "Still works. Anyone remember the sound of a good connection?")
    await app.boards.reply(pat, t.id, "Every night after 9 PM, when the rates went down.")
    await app.mail.send(lee, pat.member_id, "Saturday swap meet", "Bring the extra disk drives if you still have them.")
    web = WebServer(app)
    await web.start()
    print(f"demo ready on http://127.0.0.1:{port}/  topic={t.id} board={board.id}", flush=True)
    await asyncio.Event().wait()


async def shoot(url: str, out: Path) -> None:
    from playwright.async_api import async_playwright

    out.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        br = await p.chromium.launch()
        ctx = await br.new_context(viewport={"width": 1280, "height": 960})
        pg = await ctx.new_page()
        errors: list[str] = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        async def snap(name: str, wait: int = 1200) -> None:
            await pg.wait_for_timeout(wait)
            await pg.locator("#frame").screenshot(path=str(out / f"{name}.png"))
            print("wrote", name)

        async def route(r: str, name: str, wait: int = 1500) -> None:
            await pg.evaluate(f"location.hash = '#/{r}'")
            await pg.reload()
            await snap(name, wait)

        await pg.goto(url)
        await snap("web-01-sign-on", 800)
        await pg.fill("#mid", "PATM12A")
        await pg.fill("#pw", MEMBER_PW)
        await pg.click("text=SIGN ON")
        await snap("web-02-highlights", 2500)
        await route("menu", "web-03-directory")
        await route("news/top", "web-04-news")
        await route("weather", "web-05-weather", 2500)
        await route("sports/NFL", "web-06-sports")
        await route("markets", "web-07-markets")
        await route("mail", "web-08-mail")
        await pg.keyboard.press("1")  # Inbox
        await pg.wait_for_timeout(800)
        await pg.keyboard.press("1")  # first message
        await snap("web-09-message")
        await route("boards", "web-10-boards")
        await route("dept/computers", "web-11-shopping")
        await route("games", "web-12-games")
        await route("game/maze", "web-13-maze")
        for k in ("ArrowRight", "ArrowUp", "ArrowLeft"):
            await pg.keyboard.press(k)
            await pg.wait_for_timeout(250)
        await snap("web-13-maze", 400)
        await route("game/blackjack", "web-14-blackjack")
        await pg.get_by_role("button", name="DEAL", exact=True).click()
        await snap("web-14-blackjack", 800)
        await route("game/checkers", "web-15-checkers")
        await ctx.close()
        phone = await br.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                     device_scale_factor=2)
        pg = await phone.new_page()
        await pg.goto(url)
        await pg.fill("#mid", "PATM12A")
        await pg.fill("#pw", MEMBER_PW)
        await pg.click("text=SIGN ON")
        await pg.wait_for_timeout(2500)
        await pg.screenshot(path=str(out / "web-16-phone.png"), clip={"x": 0, "y": 0, "width": 390, "height": 300})
        print("wrote web-16-phone")
        await br.close()
        if errors:
            print("browser errors:", errors)
            raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "serve":
        asyncio.run(serve(int(sys.argv[2]) if len(sys.argv) > 2 else 28023))
    elif len(sys.argv) >= 4 and sys.argv[1] == "shoot":
        asyncio.run(shoot(sys.argv[2], Path(sys.argv[3])))
    else:
        print(__doc__)
        raise SystemExit(2)
