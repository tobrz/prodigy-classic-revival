"""THE MIDNIGHT LABYRINTH - an original first-person maze adventure.

Inspired by the general experience of early online maze games (walking corridors seen in
first person); the maze generation, rendering and content are original to this project.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

N, E, S, W = 0, 1, 2, 3
DX = [0, 1, 0, -1]
DY = [-1, 0, 1, 0]
DIR_NAMES = ["NORTH", "EAST", "SOUTH", "WEST"]


@dataclass
class Maze:
    width: int
    height: int
    seed: int
    walls: list[list[list[bool]]] = field(default_factory=list)  # walls[y][x][dir]

    @classmethod
    def generate(cls, width: int, height: int, seed: int) -> Maze:
        """A 'perfect' maze (exactly one path between any two cells) via randomized DFS."""
        m = cls(width, height, seed)
        m.walls = [[[True] * 4 for _ in range(width)] for _ in range(height)]
        rng = random.Random(seed)
        seen = {(0, 0)}
        stack = [(0, 0)]
        while stack:
            x, y = stack[-1]
            options = [d for d in range(4) if 0 <= x + DX[d] < width and 0 <= y + DY[d] < height
                       and (x + DX[d], y + DY[d]) not in seen]
            if not options:
                stack.pop()
                continue
            d = rng.choice(options)
            nx, ny = x + DX[d], y + DY[d]
            m.walls[y][x][d] = False
            m.walls[ny][nx][(d + 2) % 4] = False
            seen.add((nx, ny))
            stack.append((nx, ny))
        return m

    def wall(self, x: int, y: int, d: int) -> bool:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return True
        return self.walls[y][x][d]

    def shortest_path_len(self, start: tuple[int, int], goal: tuple[int, int]) -> int:
        from collections import deque

        q = deque([(start, 0)])
        seen = {start}
        while q:
            (x, y), dist = q.popleft()
            if (x, y) == goal:
                return dist
            for d in range(4):
                if not self.wall(x, y, d):
                    n = (x + DX[d], y + DY[d])
                    if n not in seen:
                        seen.add(n)
                        q.append((n, dist + 1))
        return -1


@dataclass
class Explorer:
    maze: Maze
    x: int = 0
    y: int = 0
    facing: int = E
    steps: int = 0
    goal: tuple[int, int] = (0, 0)
    visited: set[tuple[int, int]] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.goal = (self.maze.width - 1, self.maze.height - 1)
        self.visited.add((self.x, self.y))
        # face an open corridor at the start
        for d in (E, S, N, W):
            if not self.maze.wall(self.x, self.y, d):
                self.facing = d
                break

    def forward(self) -> bool:
        if self.maze.wall(self.x, self.y, self.facing):
            return False
        self.x += DX[self.facing]
        self.y += DY[self.facing]
        self.steps += 1
        self.visited.add((self.x, self.y))
        return True

    def turn(self, delta: int) -> None:
        self.facing = (self.facing + delta) % 4

    @property
    def won(self) -> bool:
        return (self.x, self.y) == self.goal


# Nested view rectangles (x0, y0, x1, y1) for depths 0..4 in a 48x17 viewport.
VIEW_W, VIEW_H = 48, 17
RECTS = [(0, 0, 47, 16), (8, 3, 39, 13), (15, 5, 32, 11), (20, 6, 27, 10), (22, 7, 25, 9)]


def render_view(ex: Explorer) -> list[list[tuple[str, str]]]:
    """Render the first-person view as rows of (char, style) where style is wall|edge|floor|exit|sky."""
    grid = [[(" ", "sky" if y < VIEW_H // 2 else "floor") for _ in range(VIEW_W)] for y in range(VIEW_H)]

    def put(x: int, y: int, ch: str, style: str) -> None:
        if 0 <= x < VIEW_W and 0 <= y < VIEW_H:
            grid[y][x] = (ch, style)

    def fill(x0: int, y0: int, x1: int, y1: int, ch: str, style: str) -> None:
        for yy in range(y0, y1 + 1):
            for xx in range(x0, x1 + 1):
                put(xx, yy, ch, style)

    def frame(x0: int, y0: int, x1: int, y1: int) -> None:
        for xx in range(x0, x1 + 1):
            put(xx, y0, "─", "edge")
            put(xx, y1, "─", "edge")
        for yy in range(y0, y1 + 1):
            put(x0, yy, "│", "edge")
            put(x1, yy, "│", "edge")

    m = ex.maze
    x, y, f = ex.x, ex.y, ex.facing
    left, right = (f + 3) % 4, (f + 1) % 4
    for d in range(4):
        ox, oy, ox1, oy1 = RECTS[d]
        ix, iy, ix1, iy1 = RECTS[d + 1]
        cx, cy = x + DX[f] * d, y + DY[f] * d
        # left side
        if m.wall(cx, cy, left):
            for xx in range(ox, ix + 1):
                t = (xx - ox) / max(1, ix - ox)
                top = round(oy + (iy - oy) * t)
                bot = round(oy1 - (oy1 - iy1) * t)
                for yy in range(top, bot + 1):
                    put(xx, yy, "▒", "wall")
                put(xx, top, "\\", "edge")
                put(xx, bot, "/", "edge")
        else:
            fill(ox, iy, ix, iy1, "░", "wall")
            for xx in range(ox, ix + 1):
                put(xx, iy, "─", "edge")
                put(xx, iy1, "─", "edge")
            for yy in range(iy, iy1 + 1):
                put(ix, yy, "│", "edge")
        # right side
        if m.wall(cx, cy, right):
            for xx in range(ix1, ox1 + 1):
                t = (ox1 - xx) / max(1, ox1 - ix1)
                top = round(oy + (iy - oy) * t)
                bot = round(oy1 - (oy1 - iy1) * t)
                for yy in range(top, bot + 1):
                    put(xx, yy, "▒", "wall")
                put(xx, top, "/", "edge")
                put(xx, bot, "\\", "edge")
        else:
            fill(ix1, iy, ox1, iy1, "░", "wall")
            for xx in range(ix1, ox1 + 1):
                put(xx, iy, "─", "edge")
                put(xx, iy1, "─", "edge")
            for yy in range(iy, iy1 + 1):
                put(ix1, yy, "│", "edge")
        # wall straight ahead?
        if m.wall(cx, cy, f):
            fill(ix, iy, ix1, iy1, "▓", "wall")
            frame(ix, iy, ix1, iy1)
            if (cx, cy) == ex.goal:
                _door(put, ix, iy, ix1, iy1)
            break
        nxt = (cx + DX[f], cy + DY[f])
        if nxt == ex.goal and d < 3:
            # the exit glows in the next cell's far wall
            jx, jy, jx1, jy1 = RECTS[d + 2] if d + 2 < len(RECTS) else RECTS[-1]
            _door(put, jx, jy, jx1, jy1)
    if (x, y) == ex.goal:
        fill(18, 5, 29, 11, " ", "exit")
        for i, ch in enumerate("EXIT!"):
            put(21 + i, 8, ch, "exit")
    return grid


def _door(put, x0: int, y0: int, x1: int, y1: int) -> None:
    for yy in range(y0 + 1, y1):
        for xx in range(x0 + 1, x1):
            put(xx, yy, "█", "exit")
    if x1 - x0 >= 6:
        mid = (y0 + y1) // 2
        for i, ch in enumerate("EXIT"):
            put((x0 + x1) // 2 - 2 + i, mid, ch, "exitlabel")


def level_size(level: int) -> tuple[int, int]:
    return min(4 + level * 2, 16), min(4 + level * 2, 14)
