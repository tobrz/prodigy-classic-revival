"""Games and entertainment."""

from __future__ import annotations

import asyncio
import hashlib
import random
import time
from dataclasses import dataclass, field

from ...services.catalog import load
from ...term.canvas import (
    BLACK,
    BLUE,
    BROWN,
    CYAN,
    DARKGRAY,
    GREEN,
    LIGHTCYAN,
    LIGHTGRAY,
    LIGHTGREEN,
    LIGHTRED,
    RED,
    WHITE,
    YELLOW,
)
from ..games import checkers as ck
from ..games.maze import DIR_NAMES, VIEW_H, Explorer, Maze, level_size, render_view
from ..kit import (
    BACK,
    BODY_BG,
    MenuItem,
    MenuState,
    Nav,
    Screen,
    command_for,
    confirm,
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

GAMES = [("maze", "The Midnight Labyrinth", "First-person maze adventure"),
         ("daily", "Daily Challenge", "Five questions, once a day, one leaderboard"),
         ("trivia", "Trivia", "Ten questions on everything"),
         ("hangman", "Hangman", "Guess the word letter by letter"),
         ("scramble", "Word Scramble", "Unscramble the letters"),
         ("blackjack", "Blackjack", "Beat the dealer to 21"),
         ("checkers", "Checkers", "Play the computer or another member")]


def featured(key: str) -> tuple[str, Screen]:
    screens = {"maze": MazeGame, "daily": DailyChallenge, "trivia": TriviaGame, "hangman": HangmanGame,
               "scramble": ScrambleGame, "blackjack": BlackjackGame, "checkers": CheckersLobby}
    name = next((n for k, n, _ in GAMES if k == key), "The Midnight Labyrinth")
    return name, screens.get(key, MazeGame)()


class GamesMenu(Screen):
    title = "GAMES"
    jump = "GAMES"
    help_topic = "games"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        items = [MenuItem(f"{n:<24} {d}", k) for k, n, d in GAMES] + [MenuItem("High score boards", "scores")]
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a game")
            f.canvas.text(2, f.top, "THE GAME ROOM", YELLOW, BODY_BG)
            if not s.member or s.is_guest:
                f.canvas.text(18, f.top, "(guests can play; scores are kept for members)", LIGHTGRAY, BODY_BG)
            per = draw_menu(f, items, self.st, y=2)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                if r.value == "scores":
                    return push(HighScores())
                return push(featured(r.value)[1])
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


async def _record(s: Session, game: str, score: int, detail: str = "", day: str = "") -> None:
    if s.member is not None and not s.is_guest:
        await s.app.scores.record(game, s.member, score, detail, day)


# -- The Midnight Labyrinth ---------------------------------------------------------------------
STYLE = {"wall": (CYAN, BLUE), "edge": (WHITE, BLUE), "floor": (DARKGRAY, BLACK), "sky": (BLUE, BLACK),
         "exit": (YELLOW, BROWN), "exitlabel": (WHITE, RED)}


class MazeGame(Screen):
    title = "THE MIDNIGHT LABYRINTH"
    jump = "MAZE"
    help_topic = "maze"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        intro = [("THE MIDNIGHT LABYRINTH", YELLOW), ("", WHITE),
                 ("You wake in a stone corridor lit by a thin lantern. Somewhere ahead,", WHITE),
                 ("a door glows gold: the way out. Each door leads to a deeper, larger", WHITE),
                 ("labyrinth. Find all five exits in as few steps as you can.", WHITE), ("", WHITE),
                 ("  UP arrow or W   walk forward", LIGHTCYAN), ("  LEFT / A        turn left", LIGHTCYAN),
                 ("  RIGHT / D       turn right", LIGHTCYAN), ("  DOWN / S        turn around", LIGHTCYAN),
                 ("  C               consult your map (costs 10 steps)", LIGHTCYAN),
                 ("  Q               leave the labyrinth", LIGHTCYAN), ("", WHITE),
                 ("Press ENTER to begin.", YELLOW)]
        r = await pager(s, self.title, intro, ad=False, jump=self.jump, extra_keys={"enter": "go"},
                        prompt="ENTER = begin   B = back")
        if isinstance(r, Nav) and r.kind != "back":
            return r
        if isinstance(r, Nav):
            return BACK
        seed = random.randrange(1 << 30)
        total = 0
        level = 1
        while level <= 5:
            w, h = level_size(level)
            ex = Explorer(Maze.generate(w, h, seed + level))
            par = ex.maze.shortest_path_len((0, 0), ex.goal)
            message = f"Level {level}: find the golden door."
            while not ex.won:
                f = new_frame(s, f"LABYRINTH - LEVEL {level}", ad=False, jump=self.jump,
                              prompt="Arrows/WASD move   C=map   Q=quit")
                grid = render_view(ex)
                for yy, row in enumerate(grid):
                    for xx, (ch, st) in enumerate(row):
                        fg, bg = STYLE[st]
                        f.canvas.put(2 + xx, f.top + yy, ch, _attr(fg, bg))
                px = 53
                f.canvas.text(px, f.top, "LEVEL", LIGHTCYAN, BODY_BG)
                f.canvas.text(px + 10, f.top, f"{level} of 5", WHITE, BODY_BG)
                f.canvas.text(px, f.top + 1, "FACING", LIGHTCYAN, BODY_BG)
                f.canvas.text(px + 10, f.top + 1, DIR_NAMES[ex.facing], YELLOW, BODY_BG)
                f.canvas.text(px, f.top + 2, "STEPS", LIGHTCYAN, BODY_BG)
                f.canvas.text(px + 10, f.top + 2, f"{ex.steps}", WHITE, BODY_BG)
                f.canvas.text(px, f.top + 3, "TOTAL", LIGHTCYAN, BODY_BG)
                f.canvas.text(px + 10, f.top + 3, f"{total + ex.steps}", WHITE, BODY_BG)
                f.canvas.text(px, f.top + 4, "SIZE", LIGHTCYAN, BODY_BG)
                f.canvas.text(px + 10, f.top + 4, f"{w} x {h}", WHITE, BODY_BG)
                _compass(f, px + 6, f.top + 7, ex.facing)
                f.canvas.text(px, f.top + VIEW_H - 1, message[:26], YELLOW, BODY_BG)
                await s.present(f.canvas)
                k = await s.read_key()
                if k is None or k.name in ("notify", "resize"):
                    continue
                message = ""
                c = k.char.lower() if k.is_char else ""
                if k.name == "up" or c == "w":
                    if not ex.forward():
                        message = "Solid stone blocks the way."
                elif k.name == "left" or c == "a":
                    ex.turn(-1)
                elif k.name == "right" or c == "d":
                    ex.turn(1)
                elif k.name == "down" or c == "s":
                    ex.turn(2)
                elif c == "c":
                    ex.steps += 10
                    await self._map(s, ex, level)
                elif c == "q" or k.name == "esc":
                    if await confirm(s, "LABYRINTH", "Leave the labyrinth? This run will not be scored."):
                        return BACK
            total += ex.steps
            await message_box(s, f"LEVEL {level} COMPLETE",
                              f"You found the golden door in {ex.steps} steps (the shortest route is {par}). "
                              + ("Onward, deeper into the labyrinth..." if level < 5 else "You have escaped!"))
            level += 1
        score = max(0, 5000 - total * 5)
        await _record(s, "maze", score, f"{total} steps")
        await message_box(s, "YOU ESCAPED!", f"All five labyrinths conquered in {total} steps. Score: {score}. "
                          "See JUMP: SCOREBOARD for the leaders.")
        return BACK

    async def _map(self, s: Session, ex: Explorer, level: int) -> None:
        f = new_frame(s, f"MAP - LEVEL {level}", ad=False, prompt="Press any key to return to the labyrinth")
        m = ex.maze
        ox, oy = 2, f.top
        for y in range(m.height):
            for x in range(m.width):
                cx, cy = ox + x * 3, oy + y
                if cy >= f.bottom:
                    continue
                seen = (x, y) in ex.visited
                ch = "@" if (x, y) == (ex.x, ex.y) else ("X" if (x, y) == ex.goal else ("·" if seen else " "))
                f.canvas.text(cx + 1, cy, ch, YELLOW if ch in "@X" else LIGHTGRAY, BODY_BG)
                if seen and m.wall(x, y, 3):
                    f.canvas.text(cx, cy, "│", LIGHTCYAN, BODY_BG)
                if seen and m.wall(x, y, 1):
                    f.canvas.text(cx + 2, cy, "│", LIGHTCYAN, BODY_BG)
        f.canvas.text(60, f.top, "@ = you", YELLOW, BODY_BG)
        f.canvas.text(60, f.top + 1, "X = exit", YELLOW, BODY_BG)
        f.canvas.text(60, f.top + 2, "walls shown only", LIGHTGRAY, BODY_BG)
        f.canvas.text(60, f.top + 3, "where you've been", LIGHTGRAY, BODY_BG)
        await s.present(f.canvas)
        await s.read_key()


def _attr(fg: int, bg: int):
    from ...term.canvas import Attr

    return Attr(fg, bg)


def _compass(f, x: int, y: int, facing: int) -> None:
    f.canvas.text(x, y - 1, "N", YELLOW if facing == 0 else LIGHTGRAY, BODY_BG)
    f.canvas.text(x - 3, y, "W", YELLOW if facing == 3 else LIGHTGRAY, BODY_BG)
    f.canvas.text(x, y, "+", WHITE, BODY_BG)
    f.canvas.text(x + 3, y, "E", YELLOW if facing == 1 else LIGHTGRAY, BODY_BG)
    f.canvas.text(x, y + 1, "S", YELLOW if facing == 2 else LIGHTGRAY, BODY_BG)


# -- Trivia & Daily Challenge -------------------------------------------------------------------
async def _quiz(s: Session, title: str, questions: list[dict]) -> int:
    score = 0
    for i, q in enumerate(questions):
        choice = None
        while choice is None:
            f = new_frame(s, title, ad=False, prompt="Press 1, 2, 3 or 4   Q = stop")
            f.canvas.text(2, f.top, f"QUESTION {i + 1} OF {len(questions)}", YELLOW, BODY_BG)
            f.canvas.text(60, f.top, f"SCORE {score}", LIGHTGREEN, BODY_BG)
            f.canvas.text(4, f.top + 2, q["q"][:74], WHITE, BODY_BG)
            for j, a in enumerate(q["a"]):
                f.canvas.text(6, f.top + 4 + j * 2, f"{j + 1}", YELLOW, BODY_BG)
                f.canvas.text(9, f.top + 4 + j * 2, a[:60], LIGHTCYAN, BODY_BG)
            await s.present(f.canvas)
            k = await s.read_key()
            if k is None or not k.is_char:
                if k is not None and k.name == "esc":
                    return -1
                continue
            if k.char in "1234":
                choice = int(k.char) - 1
            elif k.char.lower() == "q":
                return -1
        right = choice == q["c"]
        score += 10 if right else 0
        await message_box(s, "CORRECT!" if right else "SORRY", "That's right!" if right else
                          f"The answer was: {q['a'][q['c']]}", error=not right)
    return score


class TriviaGame(Screen):
    title = "TRIVIA"
    jump = "TRIVIA"
    help_topic = "games"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        qs = random.sample(load("games.yaml")["trivia"], 10)
        score = await _quiz(s, self.title, qs)
        if score < 0:
            return BACK
        await _record(s, "trivia", score)
        await message_box(s, "TRIVIA", f"You scored {score} out of 100.")
        return BACK


class DailyChallenge(Screen):
    title = "DAILY CHALLENGE"
    jump = "DAILY"
    help_topic = "games"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        day = s.now().date().isoformat() if s.mode == "live" else time.strftime("%Y-%m-%d")
        if s.member and not s.is_guest and await s.app.scores.played_today("daily", s.member.id, day):
            return Nav("replace", HighScores("daily", day))
        seed = int(hashlib.sha256(day.encode()).hexdigest()[:8], 16)
        qs = random.Random(seed).sample(load("games.yaml")["trivia"], 5)
        score = await _quiz(s, f"DAILY CHALLENGE {day}", qs)
        if score < 0:
            return BACK
        await _record(s, "daily", score, day=day)
        await message_box(s, "DAILY CHALLENGE", f"You scored {score} of 50. Everyone gets the same five questions "
                          "today - see how you rank!")
        return Nav("replace", HighScores("daily", day))


# -- Hangman & Scramble ---------------------------------------------------------------------------
GALLOWS = [
    ["  ┌───┐", "  │", "  │", "  │", "  │", "══╧══"],
    ["  ┌───┐", "  │   O", "  │", "  │", "  │", "══╧══"],
    ["  ┌───┐", "  │   O", "  │   │", "  │", "  │", "══╧══"],
    ["  ┌───┐", "  │   O", "  │  /│", "  │", "  │", "══╧══"],
    ["  ┌───┐", "  │   O", "  │  /│\\", "  │", "  │", "══╧══"],
    ["  ┌───┐", "  │   O", "  │  /│\\", "  │  /", "  │", "══╧══"],
    ["  ┌───┐", "  │   O", "  │  /│\\", "  │  / \\", "  │", "══╧══"],
]


class HangmanGame(Screen):
    title = "HANGMAN"
    jump = "HANGMAN"
    help_topic = "games"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        word = random.choice(load("games.yaml")["words"]).upper()
        guessed: set[str] = set()
        misses = 0
        msg = "Type a letter."
        while True:
            shown = " ".join(ch if ch in guessed else "_" for ch in word)
            f = new_frame(s, self.title, ad=False, jump=self.jump, prompt="Type a letter   ESC = give up")
            for i, ln in enumerate(GALLOWS[misses]):
                f.canvas.text(6, f.top + 2 + i, ln, WHITE, BODY_BG)
            f.canvas.text(30, f.top + 3, shown, YELLOW, BODY_BG)
            f.canvas.text(30, f.top + 6, "Tried: " + " ".join(sorted(guessed)), LIGHTCYAN, BODY_BG)
            f.canvas.text(30, f.top + 8, f"Misses left: {6 - misses}", LIGHTGREEN, BODY_BG)
            f.canvas.text(30, f.top + 10, msg[:46], WHITE, BODY_BG)
            await s.present(f.canvas)
            if all(ch in guessed for ch in word):
                score = len(word) * 10 - misses * 5
                await _record(s, "hangman", score, word)
                await message_box(s, "YOU WIN!", f"The word was {word}. Score: {score}.")
                return BACK
            if misses >= 6:
                await message_box(s, "HANGED!", f"The word was {word}. Better luck next time.", error=True)
                return BACK
            k = await s.read_key()
            if k is None or k.name in ("notify", "resize"):
                continue
            if k.name == "esc":
                return BACK
            if k.is_char and k.char.isalpha():
                ch = k.char.upper()
                if ch in guessed:
                    msg = f"You already tried {ch}."
                    continue
                guessed.add(ch)
                if ch in word:
                    msg = f"Yes! {ch} is in the word."
                else:
                    misses += 1
                    msg = f"No {ch}."


class ScrambleGame(Screen):
    title = "WORD SCRAMBLE"
    jump = "SCRAMBLE"
    help_topic = "games"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        words = random.sample(load("games.yaml")["words"], 5)
        score = 0
        for i, word in enumerate(words):
            letters = list(word)
            while "".join(letters) == word:
                random.shuffle(letters)
            scrambled = " ".join(letters)
            for tries in range(3):
                def draw(i=i, scrambled=scrambled, tries=tries, score=score):
                    f = new_frame(s, self.title, ad=False, jump=self.jump, prompt="Type your answer and press ENTER")
                    f.canvas.text(2, f.top, f"PUZZLE {i + 1} OF 5", YELLOW, BODY_BG)
                    f.canvas.text(60, f.top, f"SCORE {score}", LIGHTGREEN, BODY_BG)
                    f.canvas.center(f.top + 4, scrambled, YELLOW, BODY_BG)
                    f.canvas.center(f.top + 7, f"Tries left: {3 - tries}", LIGHTCYAN, BODY_BG)
                    return f

                ans = await input_line(s, draw, 30, 12, 20, upper=True, maxlen=20)
                if ans is None:
                    return BACK
                if ans.strip().upper() == word:
                    pts = 20 - tries * 5
                    score += pts
                    await message_box(s, "CORRECT", f"{word}! +{pts} points.")
                    break
            else:
                await message_box(s, "SCRAMBLE", f"The word was {word}.", error=True)
        await _record(s, "scramble", score)
        await message_box(s, "WORD SCRAMBLE", f"Final score: {score} of 100.")
        return BACK


# -- Blackjack -------------------------------------------------------------------------------------
SUITS = "♠♥♦♣"
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]


def hand_value(cards: list[tuple[str, str]]) -> int:
    total, aces = 0, 0
    for r, _ in cards:
        if r == "A":
            total, aces = total + 11, aces + 1
        elif r in "JQK" or r == "10":
            total += 10
        else:
            total += int(r)
    while total > 21 and aces:
        total, aces = total - 10, aces - 1
    return total


class BlackjackGame(Screen):
    title = "BLACKJACK"
    jump = "BLACKJACK"
    help_topic = "games"
    show_ad = False

    async def run(self, s: Session) -> Nav:
        member = s.member if s.member and not s.is_guest else None
        chips = member.blackjack_chips if member else 500
        best = chips
        if chips < 10:
            chips = 500
            await message_box(s, "BLACKJACK", "The house has kindly restored your bankroll to 500 chips.")
        while True:
            bet = await self._ask_bet(s, chips)
            if bet is None:
                break
            deck = [(r, su) for r in RANKS for su in SUITS] * 4
            random.shuffle(deck)
            player, dealer = [deck.pop(), deck.pop()], [deck.pop(), deck.pop()]
            msg = ""
            doubled = False
            done = hand_value(player) == 21
            while not done:
                await self._draw(s, player, dealer, chips, bet, hide=True, msg=msg or "H=hit  S=stand  D=double")
                k = await s.read_key()
                if k is None or not k.is_char:
                    continue
                c = k.char.lower()
                if c == "h":
                    player.append(deck.pop())
                    done = hand_value(player) >= 21
                elif c == "s":
                    done = True
                elif c == "d" and len(player) == 2 and chips >= bet * 2:
                    bet *= 2
                    doubled = True
                    player.append(deck.pop())
                    done = True
                else:
                    msg = "H=hit  S=stand" + ("  D=double" if len(player) == 2 else "")
            pv = hand_value(player)
            if pv <= 21 and not (pv == 21 and len(player) == 2):
                while hand_value(dealer) < 17:
                    dealer.append(deck.pop())
            dv = hand_value(dealer)
            if pv > 21:
                result, delta = "You bust.", -bet
            elif pv == 21 and len(player) == 2 and not doubled and not (dv == 21 and len(dealer) == 2):
                result, delta = "BLACKJACK! Pays 3 to 2.", bet * 3 // 2
            elif dv > 21:
                result, delta = "Dealer busts - you win!", bet
            elif pv > dv:
                result, delta = "You win!", bet
            elif pv < dv:
                result, delta = "Dealer wins.", -bet
            else:
                result, delta = "Push - your bet is returned.", 0
            chips += delta
            best = max(best, chips)
            await self._draw(s, player, dealer, chips, bet, hide=False, msg=f"{result}  Press any key.")
            await s.read_key()
            if member:
                await s.app.accounts.update(member.id, blackjack_chips=chips)
                member.blackjack_chips = chips
            if chips < 10:
                await message_box(s, "BLACKJACK", "You are out of chips. Come back any time.")
                break
        await _record(s, "blackjack", best, f"{chips} chips at close")
        return BACK

    async def _ask_bet(self, s: Session, chips: int) -> int | None:
        while True:
            def draw():
                f = new_frame(s, self.title, ad=False, jump=self.jump, prompt="Enter a bet (10-100), ENTER alone to leave")
                f.canvas.text(2, f.top, f"You have {chips} chips.", YELLOW, BODY_BG)
                f.canvas.text(2, f.top + 2, "Dealer stands on 17. Blackjack pays 3 to 2. Chips are play money.", LIGHTGRAY,
                              BODY_BG)
                f.canvas.text(2, f.top + 4, "Your bet:", WHITE, BODY_BG)
                return f

            v = await input_line(s, draw, 12, 5, 6, maxlen=4, allowed=str.isdigit)
            if not v:
                return None
            b = int(v)
            if 10 <= b <= min(100, chips):
                return b

    async def _draw(self, s: Session, player, dealer, chips, bet, *, hide: bool, msg: str) -> None:
        f = new_frame(s, self.title, ad=False, jump=self.jump, prompt=msg)
        f.canvas.text(2, f.top, f"Chips {chips}    Bet {bet}", YELLOW, BODY_BG)
        f.canvas.text(2, f.top + 2, "DEALER", LIGHTCYAN, BODY_BG)
        _cards(f, 2, f.top + 3, dealer, hide)
        if not hide:
            f.canvas.text(10, f.top + 2, f"({hand_value(dealer)})", WHITE, BODY_BG)
        f.canvas.text(2, f.top + 9, "YOU", LIGHTCYAN, BODY_BG)
        f.canvas.text(10, f.top + 9, f"({hand_value(player)})", WHITE, BODY_BG)
        _cards(f, 2, f.top + 10, player, False)
        await s.present(f.canvas)


def _cards(f, x: int, y: int, cards, hide_second: bool) -> None:
    for i, (r, su) in enumerate(cards):
        cx = x + i * 8
        if hide_second and i == 1:
            f.canvas.box(cx, y, 7, 5, BLUE, LIGHTGRAY)
            f.canvas.fill(cx + 1, y + 1, 5, 3, BLUE, LIGHTGRAY, "▒")
            continue
        fg = RED if su in "♥♦" else BLACK
        f.canvas.box(cx, y, 7, 5, BLACK, WHITE)
        f.canvas.text(cx + 1, y + 1, r, fg, WHITE)
        f.canvas.text(cx + 3, y + 2, su, fg, WHITE)
        f.canvas.text(cx + 6 - len(r), y + 3, r, fg, WHITE)


# -- Checkers ---------------------------------------------------------------------------------------
@dataclass
class Match:
    """A checkers game shared between two live sessions."""

    black: Session
    red: Session | None
    game: ck.CheckersGame = field(default_factory=ck.CheckersGame)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    accepted: bool = False
    declined: bool = False
    gone: bool = False

    def bump(self) -> None:
        self.changed.set()
        for sess in (self.black, self.red):
            if sess is not None:
                sess.notify("checkers")


class CheckersLobby(Screen):
    title = "CHECKERS"
    jump = "CHECKERS"
    help_topic = "checkers"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        while True:
            invite = s.game_invite if isinstance(s.game_invite, Match) and not s.game_invite.gone else None
            items = [MenuItem("Play against the computer", "cpu")]
            if s.member and not s.is_guest:
                items.append(MenuItem("Challenge a member who is signed on", "challenge"))
            if invite:
                items.insert(0, MenuItem(f"ACCEPT challenge from {invite.black.member.display_name}", "accept",
                                         color=YELLOW))
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a number")
            f.canvas.text(2, f.top, "American checkers: captures are required; kings move both ways.", LIGHTCYAN, BODY_BG)
            per = draw_menu(f, items, self.st, y=2)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 30)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                if r.value == "cpu":
                    return push(CheckersBoard(None, "b"))
                if r.value == "accept" and invite:
                    invite.red = s
                    invite.accepted = True
                    s.game_invite = None
                    invite.bump()
                    return push(CheckersBoard(invite, "r"))
                if r.value == "challenge":
                    m = await self._challenge(s)
                    if m is not None:
                        return push(CheckersBoard(m, "b"))
                continue
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav

    async def _challenge(self, s: Session) -> Match | None:
        others = [x for x in s.app.hub.sessions.values() if x is not s and getattr(x, "member", None)
                  and x.member.member_id != "GUEST" and x.member.member_id != s.member.member_id]
        if not others:
            self.st.message = "No other members are signed on right now."
            return None

        def draw():
            f = new_frame(s, "CHALLENGE", ad=False, prompt="Type the member ID to challenge")
            f.canvas.text(2, f.top, "Members signed on now:", YELLOW, BODY_BG)
            for i, o in enumerate(others[:12]):
                f.canvas.text(4, f.top + 2 + i, f"{o.member.member_id:<10} {o.member.display_name}", WHITE, BODY_BG)
            f.canvas.text(40, f.top + 2, "Member ID:", LIGHTCYAN, BODY_BG)
            return f

        mid = await input_line(s, draw, 51, f_top(s) + 2, 10, upper=True, maxlen=12)
        target = next((o for o in others if mid and o.member.member_id == mid.strip()), None)
        if target is None:
            self.st.message = "That member is not signed on."
            return None
        m = Match(black=s, red=None)
        target.game_invite = m
        target.notify("invite", s.member.display_name)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and not m.accepted:
            f = new_frame(s, "CHALLENGE", ad=False, prompt="ESC = cancel the challenge")
            f.canvas.center(f.top + 6, f"Waiting for {target.member.display_name} to accept...", YELLOW, BODY_BG)
            f.canvas.center(f.top + 8, "They will see your challenge in their CHECKERS room.", WHITE, BODY_BG)
            f.canvas.center(f.top + 9, f"{int(deadline - time.monotonic())} seconds left", LIGHTGRAY, BODY_BG)
            await s.present(f.canvas)
            k = await s.read_key(1)
            if k is not None and k.name == "esc":
                break
        if not m.accepted:
            m.gone = True
            if target.game_invite is m:
                target.game_invite = None
            self.st.message = "The challenge was not accepted."
            return None
        return m


def f_top(s: Session) -> int:
    return 2 if s.mode == "historical" else 1


class CheckersBoard(Screen):
    title = "CHECKERS"
    jump = "CHECKERS"
    help_topic = "checkers"
    show_ad = False

    def __init__(self, match: Match | None, side: str) -> None:
        self.match = match
        self.side = side
        self.game = match.game if match else ck.CheckersGame()

    def opponent_name(self) -> str:
        if self.match is None:
            return "the computer"
        o = self.match.red if self.side == "b" else self.match.black
        return o.member.display_name if o and o.member else "opponent"

    async def run(self, s: Session) -> Nav:
        g = self.game
        msg = "Your move, e.g. c3-d4." if g.to_move == self.side else ""
        try:
            while g.winner is None and g.resigned is None:
                if self.match and self.match.gone:
                    await message_box(s, "CHECKERS", f"{self.opponent_name()} has left the game.")
                    return BACK
                my_turn = g.to_move == self.side
                if not my_turn and self.match is None:
                    await s.present(self._frame(s, "The computer is thinking...").canvas)
                    mv = await asyncio.to_thread(ck.best_move, g.board, g.to_move, 4)
                    if mv is None:
                        g.winner = self.side
                        break
                    g.play(mv)
                    msg = f"Computer played {ck.move_name(mv)}. Your move."
                    continue
                if not my_turn:
                    f = self._frame(s, f"Waiting for {self.opponent_name()}...   R = resign")
                    await s.present(f.canvas)
                    k = await s.read_key(2)
                    if k is not None and k.is_char and k.char.lower() == "r" and await confirm(s, "RESIGN", "Resign?"):
                        g.resigned = self.side
                        self.match.bump()
                    continue
                f = self._frame(s, msg or "Your move (e.g. c3-d4).  R = resign")
                text = await input_line(s, lambda f=f: f, 60, f_top(s) + 14, 12, maxlen=20, timeout_redraw=2 if self.match else None)
                if text is None:
                    if await confirm(s, "CHECKERS", "Leave this game? It will count as resigning."):
                        g.resigned = self.side
                        if self.match:
                            self.match.bump()
                        return BACK
                    continue
                if text.strip().lower() == "r":
                    if await confirm(s, "RESIGN", "Resign this game?"):
                        g.resigned = self.side
                        if self.match:
                            self.match.bump()
                    continue
                err = g.try_move(text)
                msg = err or ""
                if not err and self.match:
                    self.match.bump()
            won = g.winner == self.side or (g.resigned is not None and g.resigned != self.side)
            if self.match is None or self.match.red is not None:
                game = "checkers" if self.match is None else "checkers-pvp"
                if won:
                    await _record(s, game, 1, f"beat {self.opponent_name()}"[:60])
            await s.present(self._frame(s, "").canvas)
            await message_box(s, "GAME OVER", "You win!" if won else f"{self.opponent_name().capitalize()} wins.")
            return BACK
        finally:
            if self.match and (g.winner is None and g.resigned is None):
                self.match.gone = True
                self.match.bump()

    def _frame(self, s: Session, msg: str):
        g = self.game
        f = new_frame(s, self.title, ad=False, jump=self.jump, prompt=msg)
        top = f.top
        flip = self.side == "r"  # each player sees their own pieces at the bottom
        for vr in range(8):
            r = 7 - vr if flip else vr
            label = str(8 - r)
            f.canvas.text(4, top + 1 + vr, label, LIGHTCYAN, BODY_BG)
            for vc in range(8):
                c = 7 - vc if flip else vc
                dark = (r + c) % 2 == 1
                bg = GREEN if dark else LIGHTGRAY
                p = g.board.get((r, c))
                ch = "   "
                fg = WHITE
                if p:
                    ch = " K " if p.isupper() else " ● "
                    fg = BLACK if p.lower() == "b" else LIGHTRED
                    if p.lower() == "r":
                        fg = RED if not dark else LIGHTRED
                f.canvas.text(6 + vc * 4, top + 1 + vr, (" " + ch + "")[:4].ljust(4), fg, bg)
        cols = "abcdefgh"[::-1] if flip else "abcdefgh"
        f.canvas.text(6, top + 9, "".join(f"  {c} " for c in cols), LIGHTCYAN, BODY_BG)
        me = "BLACK" if self.side == "b" else "RED"
        f.canvas.text(42, top + 1, f"You play {me}.", YELLOW, BODY_BG)
        f.canvas.text(42, top + 2, f"Opponent: {self.opponent_name()}"[:36], WHITE, BODY_BG)
        f.canvas.text(42, top + 4, "To move: " + ("BLACK" if g.to_move == "b" else "RED"), LIGHTGREEN, BODY_BG)
        f.canvas.text(42, top + 6, "Recent moves:", LIGHTCYAN, BODY_BG)
        for i, mv in enumerate(g.history[-5:]):
            f.canvas.text(44, top + 7 + i, mv, WHITE, BODY_BG)
        f.canvas.text(42, top + 13, "Your move:", YELLOW, BODY_BG)
        return f


class HighScores(Screen):
    title = "HIGH SCORES"
    jump = "SCOREBOARD"
    help_topic = "games"

    def __init__(self, game: str | None = None, day: str = "") -> None:
        self.game = game
        self.day = day

    async def run(self, s: Session) -> Nav:
        games = [self.game] if self.game else ["maze", "daily", "trivia", "hangman", "scramble", "blackjack",
                                               "checkers", "checkers-pvp"]
        names = {k: n for k, n, _ in GAMES} | {"checkers": "Checkers vs computer (wins)",
                                               "checkers-pvp": "Checkers vs members (wins)",
                                               "blackjack": "Blackjack (best bankroll)"}
        lines: list[tuple[str, int]] = []
        for g in games:
            label = names.get(g, g).upper() + (f" - {self.day}" if self.day and g == "daily" else "")
            lines.append((label, YELLOW))
            top = await s.app.scores.top(g, 10, day=self.day if g == "daily" else "")
            if g.startswith("checkers"):
                counts: dict[str, int] = {}
                for h in await s.app.scores.top(g, 500):
                    counts[h.member.display_name] = counts.get(h.member.display_name, 0) + 1
                rows = sorted(counts.items(), key=lambda kv: -kv[1])[:10]
                lines += [(f"  {i + 1:>2}. {n[:30]:<30} {c:>6}", WHITE) for i, (n, c) in enumerate(rows)]
                if not rows:
                    lines.append(("     No scores yet.", LIGHTGRAY))
            else:
                lines += [(f"  {i + 1:>2}. {h.member.display_name[:30]:<30} {h.score:>6}  {h.detail[:20]}", WHITE)
                          for i, h in enumerate(top)]
                if not top:
                    lines.append(("     No scores yet.", LIGHTGRAY))
            lines.append(("", WHITE))
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK

