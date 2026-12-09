"""End-to-end tests: a real server on TCP ports, real Telnet/SSH clients, all providers offline."""

from __future__ import annotations

import asyncio
import re
import time

import asyncssh
import pytest

from conftest import sign_on, wait_until
from termclient import TermClient

pytestmark = pytest.mark.e2e


async def test_opening_screen_and_registration(running):
    app, _ = running
    c = await TermClient().connect("127.0.0.1", app.settings.telnet_port)
    t = await c.wait_for("Member ID", 10)
    assert "Not affiliated" in t and "NOT encrypted" in t
    await c.line("NEW")
    await c.wait_for("display name", 10)
    await c.line("Robin Newcomer")
    await c.wait_for("Choose a password", 10)
    await c.line("robin-password-1")
    await c.wait_for("again", 10)
    await c.line("robin-password-1")
    await c.wait_for("ZIP code or city", 10)
    await c.line("")
    t = await c.wait_for("Your MEMBER ID is", 15)
    mid = re.search(r"\b([A-Z]{4}\d\d[A-Z])\b", t).group(1)
    await c.line(mid)
    await c.wait_for("SIGN-ON COMPLETE", 15)
    await c.send(" ")
    t = await c.wait_for("TODAY'S HIGHLIGHTS", 20)
    # all providers are down: the front page still works and says so instead of inventing data
    assert "Weather information is temporarily unavailable" in t
    assert "NEXT" in t and "JUMP" in t and "EXIT" in t
    await c.close()
    m = await app.accounts.get(mid)
    assert m is not None and m.display_name == "Robin Newcomer"


async def test_bad_password_and_lockout_via_terminal(running):
    app, _ = running
    m = await app.accounts.register("Lock Me", "real-password-1")
    c = await TermClient().connect("127.0.0.1", app.settings.telnet_port)
    for _ in range(3):
        await c.wait_for("Member ID", 10)
        await c.line(m.member_id)
        await c.line("wrong-password")
        await c.wait_for("not correct", 15)
    await c.close()
    assert (await app.accounts.get(m.member_id)).failed_logins == 3


async def test_mail_delivered_live_between_two_sessions(running):
    app, _ = running
    a = await app.accounts.register("Alice Able", "alice-password-1")
    b = await app.accounts.register("Bob Baker", "bob-password-12")
    ca = await sign_on(app.settings.telnet_port, a.member_id, "alice-password-1")
    cb = await sign_on(app.settings.telnet_port, b.member_id, "bob-password-12")
    assert "NEW MAIL" not in cb.text()
    await ca.send("j")
    await ca.wait_for("Word:")
    await ca.line("WRITE")
    await ca.wait_for("To (member")
    await ca.line(b.member_id)
    await ca.wait_for("Subject:")
    await ca.line("Lunch?")
    await ca.wait_for("Type your message")
    await ca.send("Meet at noon by the fountain.")
    await ca.send("\x1b")
    await ca.wait_for("FINISHED?")
    await ca.send("s")
    await ca.wait_for("delivered to " + b.member_id)
    # Bob's header shows NEW MAIL without him pressing anything
    await cb.wait_for("NEW MAIL", 10)
    await cb.send("j")
    await cb.wait_for("Word:")
    await cb.line("MAIL")
    await cb.wait_for("MESSAGE CENTER")
    await cb.send("1")
    await cb.wait_for("Lunch?")
    await cb.send("1")
    t = await cb.wait_for("fountain")
    assert "Alice Able" in t
    await ca.close()
    await cb.close()


async def test_board_post_visible_to_other_member(running):
    app, _ = running
    a = await app.accounts.register("Alice Able", "alice-password-1")
    b = await app.accounts.register("Bob Baker", "bob-password-12")
    ca = await sign_on(app.settings.telnet_port, a.member_id, "alice-password-1")
    await ca.send("j")
    await ca.wait_for("Word:")
    await ca.line("BOARDS")
    await ca.wait_for("BULLETIN BOARDS")
    await ca.send("2")
    await ca.wait_for("COMPUTERS")
    await ca.send("w")
    await ca.wait_for("Subject of")
    await ca.line("Best keyboard ever?")
    await ca.wait_for("Type your message")
    await ca.send("Buckling springs, obviously.")
    await ca.send("\x1b")
    await ca.wait_for("FINISHED?")
    await ca.send("s")
    await ca.wait_for("#1")
    cb = await sign_on(app.settings.telnet_port, b.member_id, "bob-password-12")
    await cb.send("j")
    await cb.wait_for("Word:")
    await cb.line("BOARDS")
    await cb.wait_for("BULLETIN BOARDS")
    await cb.send("2")
    t = await cb.wait_for("Best keyboard ever?")
    assert "*" in t  # unread marker
    await cb.close()
    await ca.close()


async def test_navigation_commands(running):
    app, _ = running
    c = await sign_on(app.settings.telnet_port, "SYSOP01A", "sysop-password-1")
    await c.send("m")
    await c.wait_for("SERVICE DIRECTORY")
    await c.send("h")
    await c.wait_for("HELP: MENU")
    await c.send("b")
    await c.wait_for("SERVICE DIRECTORY")
    await c.send("\x1b[H")  # Home key
    await c.wait_for("TODAY'S HIGHLIGHTS")
    await c.send("l")  # LOOK at the ad
    await c.wait_for("Advertisements on this service")
    await c.send("\x1b")  # ESC = back
    await c.wait_for("TODAY'S HIGHLIGHTS")
    await c.send("j")
    await c.wait_for("Word:")
    await c.line("NOSUCHWORD")
    await c.wait_for("is not a JUMP word")
    await c.send(" ")
    await c.wait_for("JUMP INDEX")
    await c.send("j")
    await c.wait_for("Word:")
    await c.line("SPORTS")
    t = await c.wait_for("SPORTS DESK")
    assert "SAMPLE ONLY" in t
    await c.send("j")
    await c.wait_for("Word:")
    await c.line("SYSOP")
    await c.wait_for("SYSOP FUNCTIONS")
    await c.send("e")
    await c.wait_for("sign off now")
    await c.send("y")
    await c.wait_for("Goodbye")
    await wait_until(lambda: c.closed, 5)


async def test_guest_access_is_read_only(running):
    app, _ = running
    c = await TermClient().connect("127.0.0.1", app.settings.telnet_port)
    await c.wait_for("Member ID", 10)
    await c.line("GUEST")
    await c.wait_for("visiting as a GUEST", 10)
    await c.send(" ")
    await c.wait_for("TODAY'S HIGHLIGHTS", 20)
    await c.send("j")
    await c.wait_for("Word:")
    await c.line("MAIL")
    await c.wait_for("Mail is for members")
    await c.close()


async def test_twenty_concurrent_sessions(running):
    app, _ = running
    app.settings.max_connections_per_ip = 25  # every test client comes from 127.0.0.1
    members = [await app.accounts.register(f"Load Tester {i}", f"load-password-{i}x") for i in range(20)]
    t0 = time.monotonic()
    clients = await asyncio.gather(*(sign_on(app.settings.telnet_port, m.member_id, f"load-password-{i}x")
                                     for i, m in enumerate(members)))
    assert len(app.hub.sessions) == 20

    async def browse(c: TermClient) -> None:
        for word, expect in (("NEWS", "NEWS DESK"), ("BOARDS", "BULLETIN BOARDS"), ("GAMES", "GAME ROOM")):
            await c.send("j")
            await c.wait_for("Word:", 15)
            await c.line(word)
            await c.wait_for(expect, 20)

    await asyncio.gather(*(browse(c) for c in clients))
    elapsed = time.monotonic() - t0
    await asyncio.gather(*(c.close() for c in clients))
    await wait_until(lambda: len(app.hub.sessions) == 0, 10)
    assert elapsed < 60


async def test_ssh_session(running):
    app, _ = running
    async with asyncssh.connect("127.0.0.1", app.settings.ssh_port, username="anyone", known_hosts=None,
                                password=None, client_keys=None) as conn:
        proc = await conn.create_process(term_type="xterm", term_size=(80, 25), encoding=None)
        buf = b""
        deadline = time.monotonic() + 10
        while b"Member ID" not in buf and time.monotonic() < deadline:
            buf += await asyncio.wait_for(proc.stdout.read(4096), 10)
        assert b"Connected securely over SSH" in buf
        proc.stdin.write(b"SYSOP01A\r")
        proc.stdin.write(b"sysop-password-1\r")
        buf = b""
        while b"SIGN-ON COMPLETE" not in buf and time.monotonic() < deadline + 10:
            buf += await asyncio.wait_for(proc.stdout.read(4096), 10)
        assert b"SIGN-ON COMPLETE" in buf
        proc.close()


async def test_disconnect_by_sysop_and_max_connections(running):
    app, _ = running
    m = await app.accounts.register("Kick Me", "kick-password-1")
    c = await sign_on(app.settings.telnet_port, m.member_id, "kick-password-1")
    for s in app.hub.by_member(m.member_id):
        s.kicked = "You have been disconnected by the system operator."
        s.notify("kick")
    await c.wait_for("disconnected by the system operator", 10)
    await wait_until(lambda: c.closed, 5)
    app.settings.max_connections = 0
    c2 = await TermClient().connect("127.0.0.1", app.settings.telnet_port)
    await c2.wait_for("All lines are busy", 10)
    await c2.close()


async def test_idle_timeout(running):
    app, _ = running
    app.settings.login_timeout = 1
    c = await TermClient().connect("127.0.0.1", app.settings.telnet_port)
    await c.wait_for("inactivity", 10)
    await wait_until(lambda: c.closed, 5)


async def test_historical_mode(running):
    app, _ = running
    m = await app.accounts.register("Time Traveler", "time-password-1")
    await app.accounts.update(m.id, info_mode="historical")
    c = await sign_on(app.settings.telnet_port, m.member_id, "time-password-1")
    t = c.text()
    assert "HISTORICAL MODE" in t and "1990" in t and "RETRO" in t
    await c.close()
