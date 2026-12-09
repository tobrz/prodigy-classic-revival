"""Checkers (American rules): forced captures, multi-jumps, kings; a minimax opponent."""

from __future__ import annotations

from dataclasses import dataclass, field

BLACK_SIDE, RED_SIDE = "b", "r"
Board = dict[tuple[int, int], str]  # (row, col) -> 'b' 'B' 'r' 'R'; row 0 at the top
Move = tuple[tuple[int, int], ...]  # path of squares; jumps have length >= 2 with 2-step hops


def initial_board() -> Board:
    b: Board = {}
    for r in range(8):
        for c in range(8):
            if (r + c) % 2 == 1:
                if r < 3:
                    b[(r, c)] = "r"
                elif r > 4:
                    b[(r, c)] = "b"
    return b


def side_of(piece: str) -> str:
    return piece.lower()


def _dirs(piece: str) -> list[tuple[int, int]]:
    if piece.isupper():
        return [(-1, -1), (-1, 1), (1, -1), (1, 1)]
    return [(-1, -1), (-1, 1)] if piece == "b" else [(1, -1), (1, 1)]


def _jumps_from(board: Board, pos: tuple[int, int], piece: str, captured: frozenset) -> list[Move]:
    out: list[Move] = []
    r, c = pos
    for dr, dc in _dirs(piece):
        mid = (r + dr, c + dc)
        dst = (r + 2 * dr, c + 2 * dc)
        if not (0 <= dst[0] < 8 and 0 <= dst[1] < 8):
            continue
        victim = board.get(mid)
        if victim and side_of(victim) != side_of(piece) and mid not in captured and dst not in board:
            # a man that reaches the king row stops (crowning ends the move)
            crowned = piece.islower() and dst[0] == (0 if piece == "b" else 7)
            tmp = dict(board)
            del tmp[pos]
            tmp[dst] = piece
            more = [] if crowned else _jumps_from(tmp, dst, piece, captured | {mid})
            if more:
                out += [(pos, *m) for m in more]
            else:
                out.append((pos, dst))
    return out


def legal_moves(board: Board, side: str) -> list[Move]:
    jumps: list[Move] = []
    steps: list[Move] = []
    for pos, piece in board.items():
        if side_of(piece) != side:
            continue
        jumps += _jumps_from(board, pos, piece, frozenset())
        r, c = pos
        for dr, dc in _dirs(piece):
            dst = (r + dr, c + dc)
            if 0 <= dst[0] < 8 and 0 <= dst[1] < 8 and dst not in board:
                steps.append((pos, dst))
    return jumps if jumps else steps  # captures are compulsory


def apply_move(board: Board, move: Move) -> Board:
    b = dict(board)
    piece = b.pop(move[0])
    for a, z in zip(move, move[1:], strict=False):
        if abs(a[0] - z[0]) == 2:
            b.pop(((a[0] + z[0]) // 2, (a[1] + z[1]) // 2), None)
    end = move[-1]
    if piece == "b" and end[0] == 0:
        piece = "B"
    elif piece == "r" and end[0] == 7:
        piece = "R"
    b[end] = piece
    return b


def evaluate(board: Board, side: str) -> int:
    score = 0
    for (r, _c), p in board.items():
        v = 5 if p.isupper() else 3
        if p == "b":
            v += (7 - r) // 3
        elif p == "r":
            v += r // 3
        score += v if side_of(p) == side else -v
    return score


def best_move(board: Board, side: str, depth: int = 4) -> Move | None:
    other = RED_SIDE if side == BLACK_SIDE else BLACK_SIDE

    def search(b: Board, to_move: str, d: int, alpha: float, beta: float) -> float:
        moves = legal_moves(b, to_move)
        if not moves:
            return -1000 if to_move == side else 1000
        if d == 0:
            return evaluate(b, side)
        if to_move == side:
            val = -1e9
            for m in moves:
                val = max(val, search(apply_move(b, m), other, d - 1, alpha, beta))
                alpha = max(alpha, val)
                if alpha >= beta:
                    break
            return val
        val = 1e9
        for m in moves:
            val = min(val, search(apply_move(b, m), side, d - 1, alpha, beta))
            beta = min(beta, val)
            if alpha >= beta:
                break
        return val

    moves = legal_moves(board, side)
    if not moves:
        return None
    scored = [(search(apply_move(board, m), other, depth - 1, -1e9, 1e9), i, m) for i, m in enumerate(moves)]
    scored.sort(key=lambda t: (-t[0], t[1]))
    return scored[0][2]


def parse_move(text: str) -> Move | None:
    """'c3-d4', 'c3d4' or 'c3-e5-c7' -> squares. Columns a-h left to right, rows 1-8 bottom to top."""
    t = text.lower().replace(" ", "").replace("x", "-").replace("-", "")
    if len(t) < 4 or len(t) % 2:
        return None
    out = []
    for i in range(0, len(t), 2):
        col, row = t[i], t[i + 1]
        if col not in "abcdefgh" or row not in "12345678":
            return None
        out.append((8 - int(row), "abcdefgh".index(col)))
    return tuple(out)


def square_name(pos: tuple[int, int]) -> str:
    return f"{'abcdefgh'[pos[1]]}{8 - pos[0]}"


def move_name(m: Move) -> str:
    sep = "x" if abs(m[0][0] - m[1][0]) == 2 else "-"
    return sep.join(square_name(p) for p in m)


@dataclass
class CheckersGame:
    board: Board = field(default_factory=initial_board)
    to_move: str = BLACK_SIDE
    history: list[str] = field(default_factory=list)
    winner: str | None = None
    resigned: str | None = None

    def try_move(self, text: str) -> str | None:
        """Apply a move typed by the side to move. Returns an error message or None."""
        m = parse_move(text)
        if m is None:
            return "Type a move such as c3-d4 (or c3-e5-g7 for a double jump)."
        legal = legal_moves(self.board, self.to_move)
        if m not in legal:
            if any(len(x) > 1 and abs(x[0][0] - x[1][0]) == 2 for x in legal):
                return "A capture is available, and captures are required."
            return "That move is not legal."
        self.play(m)
        return None

    def play(self, m: Move) -> None:
        self.board = apply_move(self.board, m)
        self.history.append(move_name(m))
        self.to_move = RED_SIDE if self.to_move == BLACK_SIDE else BLACK_SIDE
        if not legal_moves(self.board, self.to_move):
            self.winner = RED_SIDE if self.to_move == BLACK_SIDE else BLACK_SIDE
