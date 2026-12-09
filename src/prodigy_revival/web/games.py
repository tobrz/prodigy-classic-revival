"""Browser game sessions.

The rules, content and scoring are the same as the terminal games (same YAML content, same maze
generator, same checkers engine, same score formulas, same high-score table). State lives on the
server, so a browser cannot peek at answers or invent a score.
"""

from __future__ import annotations

import hashlib
import random
import time
from dataclasses import dataclass, field
from typing import Any

from ..services.catalog import load
from ..ui.games import checkers as ck
from ..ui.games.maze import Explorer, Maze, level_size
from ..ui.screens.games import GAMES, hand_value

GAME_NAMES = {k: n for k, n, _ in GAMES}
MAX_MISSES = 6
SUITS = ("♠", "♥", "♦", "♣")
RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")


class GameError(ValueError):
    pass


@dataclass
class Result:
    """A finished game: what to record in the shared high-score table."""

    game: str
    score: int
    detail: str = ""
    day: str = ""


@dataclass
class Quiz:
    game: str
    questions: list[dict[str, Any]]
    day: str = ""
    index: int = 0
    score: int = 0
    last: dict[str, Any] | None = None

    def view(self) -> dict[str, Any]:
        out: dict[str, Any] = {"game": self.game, "score": self.score, "total": len(self.questions),
                               "number": self.index + 1, "last": self.last, "day": self.day}
        if self.index < len(self.questions):
            q = self.questions[self.index]
            out["question"] = {"q": q["q"], "choices": q["a"]}
        else:
            out["done"] = True
        return out

    def act(self, data: dict[str, Any]) -> Result | None:
        if self.index >= len(self.questions):
            raise GameError("This quiz is over.")
        try:
            choice = int(data.get("answer"))
        except (TypeError, ValueError):
            raise GameError("Choose an answer.") from None
        q = self.questions[self.index]
        right = choice == q["c"]
        self.score += 10 if right else 0
        self.last = {"right": right, "correct": q["a"][q["c"]]}
        self.index += 1
        if self.index >= len(self.questions):
            return Result(self.game, self.score, day=self.day)
        return None


@dataclass
class Hangman:
    word: str
    guessed: set[str] = field(default_factory=set)
    misses: int = 0
    over: str = ""

    def view(self) -> dict[str, Any]:
        shown = " ".join(c if c in self.guessed or self.over else "_" for c in self.word)
        out = {"game": "hangman", "pattern": shown, "misses": self.misses, "max_misses": MAX_MISSES,
               "tried": sorted(self.guessed), "over": self.over}
        if self.over:
            out["word"] = self.word
            out["score"] = len(self.word) * 10 - self.misses * 5 if self.over == "won" else 0
        return out

    def act(self, data: dict[str, Any]) -> Result | None:
        if self.over:
            raise GameError("This game is over.")
        letter = str(data.get("letter", "")).strip().upper()[:1]
        if not letter.isalpha() or not letter.isascii():
            raise GameError("Guess a letter from A to Z.")
        if letter in self.guessed:
            raise GameError(f"You already tried {letter}.")
        self.guessed.add(letter)
        if letter not in self.word:
            self.misses += 1
        if all(c in self.guessed for c in self.word):
            self.over = "won"
            return Result("hangman", len(self.word) * 10 - self.misses * 5, self.word)
        if self.misses >= MAX_MISSES:
            self.over = "lost"
        return None


@dataclass
class Scramble:
    words: list[str]
    shuffled: list[str]
    index: int = 0
    tries: int = 0
    score: int = 0
    last: dict[str, Any] | None = None

    def view(self) -> dict[str, Any]:
        out: dict[str, Any] = {"game": "scramble", "score": self.score, "number": self.index + 1,
                               "total": len(self.words), "last": self.last}
        if self.index < len(self.words):
            out["letters"] = self.shuffled[self.index]
            out["tries_left"] = 3 - self.tries
        else:
            out["done"] = True
        return out

    def act(self, data: dict[str, Any]) -> Result | None:
        if self.index >= len(self.words):
            raise GameError("This game is over.")
        guess = str(data.get("guess", "")).strip().upper()[:30]
        word = self.words[self.index]
        if guess == word:
            pts = 20 - self.tries * 5
            self.score += pts
            self.last = {"right": True, "word": word, "points": pts}
            self._next()
        else:
            self.tries += 1
            if self.tries >= 3:
                self.last = {"right": False, "word": word, "points": 0}
                self._next()
            else:
                self.last = {"right": False, "tries_left": 3 - self.tries}
        if self.index >= len(self.words):
            return Result("scramble", self.score)
        return None

    def _next(self) -> None:
        self.index += 1
        self.tries = 0


def _deck(rng: random.Random) -> list[tuple[str, str]]:
    d = [(r, s) for s in SUITS for r in RANKS]
    rng.shuffle(d)
    return d


@dataclass
class Blackjack:
    chips: int
    best: int = 0
    deck: list[tuple[str, str]] = field(default_factory=list)
    player: list[tuple[str, str]] = field(default_factory=list)
    dealer: list[tuple[str, str]] = field(default_factory=list)
    bet: int = 0
    doubled: bool = False
    phase: str = "bet"  # bet | play | done
    message: str = "Place your bet."
    rng: random.Random = field(default_factory=random.Random)

    def __post_init__(self) -> None:
        if self.chips < 10:
            self.chips = 500
            self.message = "The house has kindly restored your bankroll to 500 chips. Place your bet."
        self.best = self.chips

    def view(self) -> dict[str, Any]:
        hide = self.phase == "play"
        return {"game": "blackjack", "chips": self.chips, "bet": self.bet, "phase": self.phase,
                "message": self.message, "player": [list(c) for c in self.player],
                "player_value": hand_value(self.player) if self.player else 0,
                "dealer": [list(c) for c in (self.dealer[:1] if hide else self.dealer)],
                "dealer_hidden": hide and len(self.dealer) > 1,
                "dealer_value": hand_value(self.dealer) if self.dealer and not hide else None,
                "can_double": self.phase == "play" and len(self.player) == 2 and self.chips >= self.bet * 2}

    def act(self, data: dict[str, Any]) -> Result | None:
        action = str(data.get("action", ""))
        if action == "leave":
            return Result("blackjack", self.best, f"{self.chips} chips at close")
        if self.phase in ("bet", "done"):
            if action != "deal":
                raise GameError("Place a bet and deal.")
            try:
                bet = int(data.get("bet", 0))
            except (TypeError, ValueError):
                raise GameError("Bets are whole chips.") from None
            if bet < 10 or bet > self.chips:
                raise GameError(f"Bet between 10 and {self.chips} chips.")
            if len(self.deck) < 15:
                self.deck = _deck(self.rng)
            self.bet, self.doubled = bet, False
            self.player = [self.deck.pop(), self.deck.pop()]
            self.dealer = [self.deck.pop(), self.deck.pop()]
            self.phase = "play"
            self.message = "Hit, stand or double?"
            if hand_value(self.player) == 21:
                self._settle()
            return None
        if action == "hit":
            self.player.append(self.deck.pop())
            if hand_value(self.player) >= 21:
                self._settle()
        elif action == "double":
            if len(self.player) != 2 or self.chips < self.bet * 2:
                raise GameError("You can double only on your first two cards, with chips to cover it.")
            self.bet *= 2
            self.doubled = True
            self.player.append(self.deck.pop())
            self._settle()
        elif action == "stand":
            self._settle()
        else:
            raise GameError("Hit, stand or double.")
        return None

    def _settle(self) -> None:
        pv = hand_value(self.player)
        if pv <= 21:
            while hand_value(self.dealer) < 17:
                self.dealer.append(self.deck.pop())
        dv = hand_value(self.dealer)
        bj = pv == 21 and len(self.player) == 2 and not self.doubled
        dealer_bj = dv == 21 and len(self.dealer) == 2
        if pv > 21:
            result, delta = "You bust.", -self.bet
        elif bj and not dealer_bj:
            result, delta = "BLACKJACK! Pays 3 to 2.", self.bet * 3 // 2
        elif dv > 21:
            result, delta = "Dealer busts - you win!", self.bet
        elif pv > dv:
            result, delta = "You win!", self.bet
        elif pv < dv:
            result, delta = "Dealer wins.", -self.bet
        else:
            result, delta = "Push - your bet is returned.", 0
        self.chips += delta
        self.best = max(self.best, self.chips)
        self.phase = "done"
        self.message = result
        if self.chips < 10:
            self.chips = 500
            self.message += " The house has restored your bankroll to 500 chips."


@dataclass
class MazeRun:
    seed: int
    level: int = 1
    total: int = 0
    explorer: Explorer | None = None
    message: str = ""
    finished: bool = False

    def __post_init__(self) -> None:
        self._start_level()

    def _start_level(self) -> None:
        w, h = level_size(self.level)
        self.explorer = Explorer(Maze.generate(w, h, self.seed + self.level))
        self.message = f"Level {self.level}: find the golden door."

    def view(self) -> dict[str, Any]:
        ex = self.explorer
        assert ex is not None
        m = ex.maze
        walls = [[sum(1 << d for d in range(4) if m.wall(x, y, d)) for x in range(m.width)] for y in range(m.height)]
        return {"game": "maze", "level": self.level, "levels": 5, "width": m.width, "height": m.height,
                "walls": walls, "x": ex.x, "y": ex.y, "facing": ex.facing, "steps": ex.steps, "total": self.total,
                "goal": list(ex.goal), "visited": sorted([list(v) for v in ex.visited]),
                "par": m.shortest_path_len((0, 0), ex.goal), "message": self.message, "finished": self.finished,
                "score": max(0, 5000 - self.total * 5) if self.finished else None}

    def act(self, data: dict[str, Any]) -> Result | None:
        if self.finished:
            raise GameError("You have already escaped.")
        ex = self.explorer
        assert ex is not None
        a = str(data.get("action", ""))
        if a == "forward":
            self.message = "" if ex.forward() else "A wall blocks the way."
        elif a == "back":
            ex.turn(2)
            moved = ex.forward()
            ex.turn(2)
            self.message = "" if moved else "A wall is behind you."
        elif a == "left":
            ex.turn(-1)
            self.message = ""
        elif a == "right":
            ex.turn(1)
            self.message = ""
        else:
            raise GameError("Move forward, back, left or right.")
        if ex.won:
            self.total += ex.steps
            if self.level >= 5:
                self.finished = True
                score = max(0, 5000 - self.total * 5)
                self.message = f"You have escaped all five labyrinths in {self.total} steps!"
                return Result("maze", score, f"{self.total} steps")
            par = ex.maze.shortest_path_len((0, 0), ex.goal)
            done = self.level
            self.level += 1
            self._start_level()
            self.message = (f"Level {done} complete in {ex.steps} steps (shortest route {par}). "
                            f"Onward to level {self.level}...")
        return None


@dataclass
class Checkers:
    game: ck.CheckersGame = field(default_factory=ck.CheckersGame)
    message: str = "You play black and move first. Captures are required."
    last_ai: str = ""

    def view(self) -> dict[str, Any]:
        g = self.game
        return {"game": "checkers", "board": {f"{r},{c}": p for (r, c), p in g.board.items()},
                "to_move": g.to_move, "winner": g.winner, "message": self.message, "last_ai": self.last_ai,
                "history": g.history[-12:],
                "legal": [ck.move_name(m) for m in ck.legal_moves(g.board, g.to_move)] if not g.winner else []}

    def act(self, data: dict[str, Any]) -> Result | None:
        g = self.game
        if g.winner:
            raise GameError("This game is over.")
        if str(data.get("action", "")) == "resign":
            g.winner = ck.RED_SIDE
            self.message = "You resigned. The computer wins."
            return None
        err = g.try_move(str(data.get("move", ""))[:20])
        if err:
            raise GameError(err)
        if g.winner:
            self.message = "You win! The computer has no moves left."
            return Result("checkers", 1, "beat the computer")
        mv = ck.best_move(g.board, ck.RED_SIDE, 3)
        if mv is not None:
            g.play(mv)
            self.last_ai = ck.move_name(mv)
            self.message = f"The computer played {self.last_ai}. Your move."
        if g.winner == ck.RED_SIDE:
            self.message = f"The computer played {self.last_ai} and wins."
        return None


def daily_questions(day: str) -> list[dict[str, Any]]:
    seed = int(hashlib.sha256(day.encode()).hexdigest()[:8], 16)
    return random.Random(seed).sample(load("games.yaml")["trivia"], 5)


def new_game(kind: str, *, chips: int = 500, day: str = "") -> Any:
    data = load("games.yaml")
    if kind == "trivia":
        return Quiz("trivia", random.sample(data["trivia"], 10))
    if kind == "daily":
        return Quiz("daily", daily_questions(day), day=day)
    if kind == "hangman":
        return Hangman(random.choice(data["words"]).upper())
    if kind == "scramble":
        words = [w.upper() for w in random.sample(data["words"], 5)]
        shuffled = []
        for w in words:
            letters = list(w)
            while "".join(letters) == w:
                random.shuffle(letters)
            shuffled.append(" ".join(letters))
        return Scramble(words, shuffled)
    if kind == "blackjack":
        return Blackjack(chips)
    if kind == "maze":
        return MazeRun(random.randrange(1 << 30))
    if kind == "checkers":
        return Checkers()
    raise GameError("Unknown game.")


class GameTable:
    """In-memory game state per browser session, with idle expiry."""

    def __init__(self, idle_seconds: int = 3600) -> None:
        self.idle = idle_seconds
        self._games: dict[tuple[str, str], tuple[float, Any]] = {}

    def put(self, sid: str, kind: str, game: Any) -> None:
        self._sweep()
        self._games[(sid, kind)] = (time.monotonic(), game)

    def get(self, sid: str, kind: str) -> Any | None:
        v = self._games.get((sid, kind))
        if v is None:
            return None
        self._games[(sid, kind)] = (time.monotonic(), v[1])
        return v[1]

    def drop(self, sid: str, kind: str | None = None) -> None:
        for k in [k for k in self._games if k[0] == sid and (kind is None or k[1] == kind)]:
            del self._games[k]

    def _sweep(self) -> None:
        cutoff = time.monotonic() - self.idle
        for k in [k for k, (t, _) in self._games.items() if t < cutoff]:
            del self._games[k]
