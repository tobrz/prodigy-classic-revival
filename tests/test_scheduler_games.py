"""Background jobs, migrations and game engines."""

from __future__ import annotations

import asyncio

from sqlalchemy import create_engine, inspect

from prodigy_revival.scheduler import Scheduler
from prodigy_revival.ui.games import checkers as ck
from prodigy_revival.ui.games.maze import VIEW_H, VIEW_W, Explorer, Maze, render_view
from prodigy_revival.ui.screens.games import hand_value


async def test_single_leader_across_instances(app):
    s1 = Scheduler(app.db, "one")
    s2 = Scheduler(app.db, "two")
    assert await s1._acquire_lease()
    assert not await s2._acquire_lease()
    assert await s1._acquire_lease()  # renew
    assert await s1.leader() == "one"


async def test_jobs_run_trigger_and_survive_failures(app):
    sch = Scheduler(app.db, "solo")
    ran: list[str] = []

    async def good():
        ran.append("good")

    async def bad():
        ran.append("bad")
        raise RuntimeError("provider exploded")

    sch.add("good", 3600, good)
    sch.add("bad", 3600, bad)
    sch.start()
    for _ in range(100):
        if "good" in ran and "bad" in ran:
            break
        await asyncio.sleep(0.05)
    assert sch.jobs["bad"].failures == 1 and "exploded" in sch.jobs["bad"].last_error
    assert sch.jobs["good"].last_ok is not None
    before = ran.count("good")
    assert sch.trigger("good")
    for _ in range(100):
        if ran.count("good") > before:
            break
        await asyncio.sleep(0.05)
    assert ran.count("good") == before + 1
    await sch.stop()


async def test_job_timeout_is_bounded(app):
    sch = Scheduler(app.db, "t")

    async def slow():
        await asyncio.sleep(30)

    sch.add("slow", 3600, slow, timeout=0.2)
    sch.start()
    for _ in range(60):
        if sch.jobs["slow"].failures:
            break
        await asyncio.sleep(0.05)
    assert sch.jobs["slow"].failures == 1
    await sch.stop()


def test_migrations_create_schema(tmp_path):
    from prodigy_revival.db import Database

    url = f"sqlite:///{tmp_path / 'm.db'}"
    Database(f"sqlite+aiosqlite:///{tmp_path / 'm.db'}", url).migrate()
    tables = set(inspect(create_engine(url)).get_table_names())
    assert {"members", "mail", "boards", "posts", "news_items", "cache", "alembic_version"} <= tables
    Database(f"sqlite+aiosqlite:///{tmp_path / 'm.db'}", url).migrate()  # idempotent


def test_maze_is_perfect_and_solvable():
    for seed in range(20):
        m = Maze.generate(8, 7, seed)
        ex = Explorer(m)
        assert m.shortest_path_len((0, 0), ex.goal) > 0
        # a perfect maze on N cells has exactly N-1 passages
        passages = sum(1 for y in range(m.height) for x in range(m.width) for d in (1, 2) if not m.wall(x, y, d))
        assert passages == m.width * m.height - 1


def test_maze_explorer_and_view():
    m = Maze.generate(5, 5, 3)
    ex = Explorer(m)
    grid = render_view(ex)
    assert len(grid) == VIEW_H and all(len(r) == VIEW_W for r in grid)
    moved = ex.forward()
    assert moved and ex.steps == 1
    for _ in range(4):
        ex.turn(1)
    assert 0 <= ex.facing < 4


def test_checkers_rules():
    g = ck.CheckersGame()
    assert len(ck.legal_moves(g.board, ck.BLACK_SIDE)) == 7
    assert g.try_move("a3-b4") is None and g.to_move == ck.RED_SIDE
    assert "not legal" in g.try_move("a3-b4")
    # forced capture
    b = {(4, 3): "b", (3, 4): "r"}
    moves = ck.legal_moves(b, ck.BLACK_SIDE)
    assert moves == [((4, 3), (2, 5))]
    # multi-jump
    b = {(6, 1): "b", (5, 2): "r", (3, 4): "r"}
    assert ((6, 1), (4, 3), (2, 5)) in ck.legal_moves(b, ck.BLACK_SIDE)
    after = ck.apply_move(b, ((6, 1), (4, 3), (2, 5)))
    assert after == {(2, 5): "b"}
    # crowning
    assert ck.apply_move({(1, 2): "b"}, ((1, 2), (0, 3))) == {(0, 3): "B"}
    assert ck.parse_move("c3-e5-g7") == ((5, 2), (3, 4), (1, 6))
    assert ck.parse_move("zz") is None


def test_checkers_ai_returns_legal_move():
    g = ck.CheckersGame()
    g.try_move("c3-d4")
    mv = ck.best_move(g.board, ck.RED_SIDE, 3)
    assert mv in ck.legal_moves(g.board, ck.RED_SIDE)


def test_blackjack_values():
    assert hand_value([("A", "♠"), ("K", "♥")]) == 21
    assert hand_value([("A", "♠"), ("A", "♥"), ("9", "♦")]) == 21
    assert hand_value([("10", "♠"), ("9", "♥"), ("5", "♦")]) == 24
