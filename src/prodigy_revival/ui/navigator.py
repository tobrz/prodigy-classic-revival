"""The navigation loop and the JUMP-word directory."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from ..term.canvas import BLACK, LIGHTGRAY, YELLOW
from .kit import BACK, Frame, Screen, confirm, input_line, message_box, new_frame
from .session import Disconnect, Session

log = logging.getLogger(__name__)
MAX_DEPTH = 40


@dataclass
class JumpWord:
    word: str
    description: str
    factory: Callable[[], Screen]
    sysop: bool = False
    member_only: bool = False


def jump_words() -> dict[str, JumpWord]:
    from .screens import (
        admin,
        boards,
        finance,
        games,
        highlights,
        mail,
        member,
        misc,
        news,
        shop,
        sports,
        weather,
    )

    words: list[JumpWord] = [
        JumpWord("HIGHLIGHTS", "Today's Highlights", highlights.Highlights),
        JumpWord("MENU", "The service directory", misc.Directory),
        JumpWord("INDEX", "Alphabetical index of JUMP words", misc.JumpIndex),
        JumpWord("NEWS", "News headlines (all categories)", news.NewsMenu),
        JumpWord("HEADLINES", "Top headlines", lambda: news.Headlines(None)),
        JumpWord("NATIONAL", "National news", lambda: news.Headlines("national")),
        JumpWord("WORLD", "World news", lambda: news.Headlines("world")),
        JumpWord("BUSINESS", "Business news", lambda: news.Headlines("business")),
        JumpWord("TECHNOLOGY", "Technology news", lambda: news.Headlines("technology")),
        JumpWord("TECH", "Technology news", lambda: news.Headlines("technology")),
        JumpWord("SCIENCE", "Science news", lambda: news.Headlines("science")),
        JumpWord("ENTERTAINMENT", "Entertainment news", lambda: news.Headlines("entertainment")),
        JumpWord("LOCAL", "Local news", lambda: news.Headlines("local")),
        JumpWord("WEATHER", "Weather for your location", weather.WeatherMenu),
        JumpWord("FORECAST", "Forecast for your location", weather.WeatherReport),
        JumpWord("SPORTS", "Sports scores and news", sports.SportsMenu),
        JumpWord("SCORES", "Sports scores", sports.SportsMenu),
        *[JumpWord(lg, f"{lg} scores", (lambda lg=lg: sports.Scoreboard(lg))) for lg in
          ("NFL", "NBA", "NHL", "MLB", "NCAAF", "NCAAB")],
        JumpWord("MARKETS", "Markets and finance", finance.FinanceMenu),
        JumpWord("FINANCE", "Markets and finance", finance.FinanceMenu),
        JumpWord("QUOTE", "Look up a stock quote", finance.QuoteLookup),
        JumpWord("WATCHLIST", "Your stock watchlist", finance.Watchlist, member_only=True),
        JumpWord("CURRENCY", "Currency exchange rates", finance.Currencies),
        JumpWord("CALC", "Financial calculators", finance.Calculators),
        JumpWord("MAIL", "Message Center", mail.MailMenu, member_only=True),
        JumpWord("WRITE", "Write a new message", mail.Compose, member_only=True),
        JumpWord("BOARDS", "Bulletin boards", boards.BoardList),
        JumpWord("BB", "Bulletin boards", boards.BoardList),
        JumpWord("SHOP", "Shopping (simulation)", shop.ShopMenu),
        JumpWord("CART", "Your shopping cart", shop.Cart, member_only=True),
        JumpWord("GAMES", "Games and entertainment", games.GamesMenu),
        JumpWord("MAZE", "The Midnight Labyrinth", games.MazeGame),
        JumpWord("TRIVIA", "Trivia", games.TriviaGame),
        JumpWord("DAILY", "Today's daily challenge", games.DailyChallenge),
        JumpWord("HANGMAN", "Hangman", games.HangmanGame),
        JumpWord("SCRAMBLE", "Word scramble puzzles", games.ScrambleGame),
        JumpWord("BLACKJACK", "Blackjack", games.BlackjackGame),
        JumpWord("CHECKERS", "Checkers (computer or member)", games.CheckersLobby),
        JumpWord("SCOREBOARD", "High scores", games.HighScores),
        JumpWord("MEMBER", "Member services", member.MemberServices),
        JumpWord("PASSWORD", "Change your password", member.ChangePassword, member_only=True),
        JumpWord("TERMINAL", "Terminal settings", member.TerminalSettings),
        JumpWord("PATH", "Edit your PATH list", member.PathEditor, member_only=True),
        JumpWord("ONLINE", "Who is signed on", misc.WhosOnline),
        JumpWord("DIRECTORY", "Member directory", misc.MemberDirectory),
        JumpWord("ANNOUNCEMENTS", "Service announcements", misc.Announcements),
        JumpWord("STATS", "Service statistics", misc.ServiceStats),
        JumpWord("ABOUT", "About this service", misc.About),
        JumpWord("MODE", "Live or historical mode", member.ModeSwitch),
        JumpWord("SYSOP", "System operator functions", admin.SysopMenu, sysop=True),
    ]
    return {w.word: w for w in words}


async def resolve_jump(s: Session, word: str) -> Screen | None:
    words = jump_words()
    w = word.strip().upper()
    jw = words.get(w)
    if jw is None:
        matches = [k for k in words if k.startswith(w)] if len(w) >= 3 else []
        if len(matches) == 1:
            jw = words[matches[0]]
    if jw is None:
        return None
    if jw.sysop and not (s.member and s.member.is_sysop):
        return None
    return jw.factory()


async def ask_jump(s: Session, base: Frame | None = None) -> Screen | None:
    def draw() -> Frame:
        f = new_frame(s, "JUMP", ad=False)
        f.canvas.box(14, 7, 52, 7, BLACK, LIGHTGRAY, double=True, title="JUMP")
        f.canvas.text(17, 9, "Type a JUMP word and press ENTER.", BLACK, LIGHTGRAY)
        f.canvas.text(17, 11, "(? or ENTER alone shows the index)", BLACK, LIGHTGRAY)
        f.canvas.text(17, 10, "Word:", YELLOW, LIGHTGRAY)
        return f

    word = await input_line(s, draw, 23, 10, 24, upper=True, maxlen=20,
                            allowed=lambda c: c.isalnum() or c == "?")
    if word is None:
        return None
    from .screens.misc import JumpIndex

    if not word or word == "?":
        return JumpIndex()
    screen = await resolve_jump(s, word)
    if screen is None:
        await message_box(s, "JUMP", f'"{word}" is not a JUMP word. The index will be shown next.')
        return JumpIndex()
    return screen


async def run(s: Session, first: Screen) -> None:
    from .screens.help import HelpScreen
    from .screens.highlights import Highlights
    from .screens.misc import AdPage, Directory

    stack: list[Screen] = [first]
    while stack:
        scr = stack[-1]
        s.screen_title = scr.title
        if scr.show_ad:
            await s.next_ad()
        try:
            nav = await scr.run(s)
        except Disconnect:
            raise
        except Exception:
            log.exception("screen error", extra={"screen": type(scr).__name__,
                                                 "member": s.member.member_id if s.member else ""})
            await message_box(s, "SERVICE MESSAGE",
                              "Sorry - this feature had a problem displaying. Please try again later. "
                              "The problem has been logged for the system operator.", error=True)
            nav = BACK
        if nav.kind == "push" and nav.screen is not None:
            stack.append(nav.screen)
            if len(stack) > MAX_DEPTH:
                del stack[1]
        elif nav.kind == "replace" and nav.screen is not None:
            stack[-1] = nav.screen
        elif nav.kind == "back":
            if len(stack) > 1:
                stack.pop()
        elif nav.kind == "home":
            stack = [Highlights()]
        elif nav.kind == "menu":
            idx = next((i for i, x in enumerate(stack) if isinstance(x, Directory)), None)
            if idx is not None:
                del stack[idx + 1:]
            else:
                stack.append(Directory())
        elif nav.kind == "jump":
            target = await resolve_jump(s, nav.word) if nav.word else await ask_jump(s)
            if target is not None:
                stack.append(target)
        elif nav.kind == "path":
            words = list(s.member.path_words or []) if s.member else []
            if not words:
                await message_box(s, "PATH", "Your PATH list is empty. Use JUMP: PATH to choose the places "
                                  "you visit most; then P takes you to each in turn.")
                continue
            s.path_index = (s.path_index + 1) % len(words)
            target = await resolve_jump(s, words[s.path_index])
            if target is not None:
                stack.append(target)
        elif nav.kind == "look":
            if s.ad is not None:
                stack.append(AdPage(s.ad.id))
        elif nav.kind == "help":
            stack.append(HelpScreen(scr.help_topic))
        elif nav.kind == "logoff":
            if await confirm(s, "EXIT", "Do you want to sign off now?"):
                return
        if len(stack) > MAX_DEPTH:
            stack = stack[-MAX_DEPTH:]
