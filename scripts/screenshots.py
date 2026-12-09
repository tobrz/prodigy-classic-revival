"""Capture genuine screenshots of the running application for the documentation.

Starts a real server in-process, signs on over Telnet with a pyte terminal emulator, walks
through the service, and renders each screen to a PNG with Pillow. Weather, sports and
currency data are live from the configured free providers. News comes from a small sample
feed written for this project, so the public repository does not redistribute third-party
article text; on a real installation those screens show the configured live feeds.

    uv run python scripts/screenshots.py [output-dir]
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from prodigy_revival.app import App
from prodigy_revival.config import Settings
from prodigy_revival.net.server import Server
from termclient import TermClient

SAMPLE_FEED = """<?xml version="1.0"?><rss version="2.0"><channel><title>Sample Wire</title>
<item><title>City opens new public library branch with 1,200 computers</title>
<link>https://example.org/news/library</link><pubDate>{d}</pubDate>
<description>SAMPLE STORY written for the screenshots. The branch offers free classes on modems,
online services and electronic mail, and expects long lines on Saturdays.</description></item>
<item><title>Volunteers restore a 1980s home computer lab for the science museum</title>
<link>https://example.org/news/museum</link><pubDate>{d}</pubDate>
<description>SAMPLE STORY. Thirty machines, two dot-matrix printers and one very loud modem
are back in working order.</description></item>
<item><title>Regional power company finishes grid upgrade ahead of schedule</title>
<link>https://example.org/news/grid</link><pubDate>{d}</pubDate>
<description>SAMPLE STORY. Crews replaced 40 miles of line.</description></item>
<item><title>School board approves keyboarding class for every sixth grader</title>
<link>https://example.org/news/school</link><pubDate>{d}</pubDate>
<description>SAMPLE STORY.</description></item>
<item><title>Amateur astronomers report bright meteor over three states</title>
<link>https://example.org/news/meteor</link><pubDate>{d}</pubDate>
<description>SAMPLE STORY.</description></item>
</channel></rss>"""

# IBM CGA/VGA text-mode palette
PALETTE = {
    "black": (0, 0, 0), "red": (170, 0, 0), "green": (0, 170, 0), "brown": (170, 85, 0),
    "blue": (0, 0, 170), "magenta": (170, 0, 170), "cyan": (0, 170, 170), "white": (170, 170, 170),
    "brightblack": (85, 85, 85), "brightred": (255, 85, 85), "brightgreen": (85, 255, 85),
    "brightbrown": (255, 255, 85), "brightblue": (85, 85, 255), "brightmagenta": (255, 85, 255),
    "brightcyan": (85, 255, 255), "brightwhite": (255, 255, 255),
}
FONT_CANDIDATES = ["/System/Library/Fonts/Menlo.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                   "/usr/share/fonts/TTF/DejaVuSansMono.ttf"]


def color(name: str, bold: bool, default: str) -> tuple[int, int, int]:
    if name == "default":
        name = default
    if name == "yellow":
        name = "brown"
    if bold and not name.startswith("bright"):
        name = "bright" + name
    return PALETTE.get(name, PALETTE[default])


def render_png(client: TermClient, path: Path) -> None:
    font = ImageFont.truetype(next(f for f in FONT_CANDIDATES if Path(f).exists()), 18)
    cw = round(font.getlength("M"))
    ch = 24
    img = Image.new("RGB", (cw * client.cols + 16, ch * client.rows + 16), (0, 0, 0))
    d = ImageDraw.Draw(img)
    for y in range(client.rows):
        row = client.screen.buffer[y]
        for x in range(client.cols):
            c = row[x]
            fg = color(c.fg, c.bold, "white")
            bg = color(c.bg, False, "black")
            if c.reverse:
                fg, bg = bg, fg
            px, py = 8 + x * cw, 8 + y * ch
            d.rectangle([px, py, px + cw - 1, py + ch - 1], fill=bg)
            if c.data.strip():
                d.text((px, py + 2), c.data, font=font, fill=fg)
    img.save(path, optimize=True)
    print("wrote", path)


async def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    real = httpx.AsyncHTTPTransport(retries=1)
    feed = SAMPLE_FEED.format(d=__import__("email.utils").utils.formatdate(usegmt=True)).encode()

    class Mixed(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == "sample-feed.invalid":
                return httpx.Response(200, content=feed)
            return await real.handle_async_request(request)

    st = Settings(_env_file=None, data_dir=tmp, bind_host="127.0.0.1", telnet_port=23999, enable_ssh=False,
                  log_level="WARNING", log_format="text", default_location="53703", sports_leagues="NFL,NBA,NHL")
    app = App(st, transport=Mixed())
    await app.startup(run_jobs=False)
    from prodigy_revival.db.models import FeedSource

    async with app.db.tx() as s:
        for f in (await s.execute(__import__("sqlalchemy").select(FeedSource))).scalars():
            await s.delete(f)
    await app.news.add_source("Sample Wire", "https://sample-feed.invalid/rss", "national")
    await app.news.refresh_all()
    await app.refresh_weather()
    await app.refresh_sports()
    await app.refresh_finance()
    pat = await app.accounts.register("Pat Morgan", "screenshot-pass-1")
    lee = await app.accounts.register("Lee Chang", "screenshot-pass-2")
    board = next(b for b, *_ in await app.boards.boards() if "Vintage" in b.name)
    t = await app.boards.new_topic(lee, board.id, "Found my old 2400 baud modem!",
                                   "Still works. Anyone remember the sound of a good connection?")
    await app.boards.reply(pat, t.id, "Every night after 9 PM, when the rates went down.")
    await app.mail.send(lee, pat.member_id, "Saturday swap meet", "Bring the extra disk drives if you still have them.")
    srv = Server(app)
    await srv.start()

    c = await TermClient().connect("127.0.0.1", st.telnet_port)
    await c.wait_for("Member ID", 10)
    await c.settle(0.5)
    render_png(c, out / "01-sign-on.png")
    await c.line(pat.member_id)
    await c.line("screenshot-pass-1")
    await c.wait_for("SIGN-ON COMPLETE", 20)
    await c.send(" ")
    await c.wait_for("TODAY'S HIGHLIGHTS", 30)
    await c.settle(1)
    render_png(c, out / "02-highlights.png")

    async def jump(word: str, expect: str, name: str, keys: list[tuple[str, str]] | None = None) -> None:
        await c.send("j")
        await c.wait_for("Word:")
        await c.line(word)
        await c.wait_for(expect, 30)
        for k, e in keys or []:
            await c.send(k)
            await c.wait_for(e, 30)
        await c.settle(0.8)
        render_png(c, out / name)

    await jump("MENU", "SERVICE DIRECTORY", "03-directory.png")
    await jump("NEWS", "NEWS DESK", "04-news.png", [("1", "Choose a story"), ("1", "SAMPLE STORY")])
    await jump("WEATHER", "WEATHER CENTER", "05-weather.png", [("1", "FORECAST")])
    await jump("SPORTS", "SPORTS DESK", "06-sports.png", [("2", "YESTERDAY")])
    await jump("MARKETS", "MARKET", "07-markets.png")
    await jump("MAIL", "MESSAGE CENTER", "08-mail.png", [("1", "Saturday swap meet")])
    await jump("BOARDS", "BULLETIN BOARDS", "09-boards.png")
    await c.send("j")
    await c.wait_for("Word:")
    await c.line("SHOP")
    await c.wait_for("SHOPPING", 10)
    await c.send("1")
    await c.settle(0.8)
    render_png(c, out / "10-shopping.png")
    await jump("GAMES", "GAME ROOM", "11-games.png")
    await jump("MAZE", "LABYRINTH", "12-maze.png", [("\r", "LEVEL")])
    await c.close()
    await srv.stop(grace=1)
    await app.shutdown()


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshots"))
