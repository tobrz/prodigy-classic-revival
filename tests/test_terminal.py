"""Terminal layer: key decoding, rendering, charsets, Telnet negotiation."""

from __future__ import annotations

import asyncio

from prodigy_revival.net.terminal import DO, IAC, OPT_NAWS, OPT_TTYPE, SB, SE, WILL, TelnetTerminal
from prodigy_revival.term.canvas import BLUE, WHITE, YELLOW, Canvas, wrap
from prodigy_revival.term.keys import KeyParser
from prodigy_revival.term.renderer import Renderer, encode_text, to_ascii


def names(keys):
    return [str(k) for k in keys]


def test_keys_basic_and_sequences():
    p = KeyParser()
    keys = p.feed(b"ab\r\n\x1b[A\x1b[B\x1b[C\x1b[D\x1bOP\x1b[11~\x1b[3~\x1b[H\x1b[5~\x7f\x08\t")
    assert names(keys) == ["a", "b", "<enter>", "<up>", "<down>", "<right>", "<left>", "<f1>", "<f1>",
                           "<delete>", "<home>", "<pgup>", "<backspace>", "<backspace>", "<tab>"]


def test_cr_nul_and_crlf_are_single_enter():
    p = KeyParser()
    assert names(p.feed(b"x\r\x00y\r\nz\n")) == ["x", "<enter>", "y", "<enter>", "z", "<enter>"]


def test_lone_escape_needs_flush_and_split_sequence():
    p = KeyParser()
    assert p.feed(b"\x1b") == []
    assert p.pending_escape
    assert names(p.flush()) == ["<esc>"]
    assert p.feed(b"\x1b[") == []
    assert names(p.feed(b"A")) == ["<up>"]


def test_utf8_and_cp437_input():
    assert names(KeyParser("utf-8").feed("é".encode())) == ["é"]
    assert names(KeyParser("cp437").feed(b"\x82")) == ["é"]


def test_control_chars_mapped():
    p = KeyParser()
    assert names(p.feed(b"\x0c\x15\x03")) == ["<redraw>", "<kill>", "<interrupt>"]


def test_wrap():
    assert wrap("one two three four", 9) == ["one two", "three", "four"]
    assert wrap("a\n\nb", 10) == ["a", "", "b"]
    assert wrap("x" * 25, 10) == ["x" * 10, "x" * 10, "x" * 5]


def test_renderer_full_then_diff_only():
    r = Renderer(80, 24, "utf-8")
    c = Canvas(80, 24)
    c.fill(0, 0, 80, 24, BLUE)
    c.text(2, 2, "HELLO", WHITE, BLUE)
    first = r.render(c)
    assert b"\x1b[2J" in first and b"HELLO" in first
    assert r.render(c.copy()) .count(b"HELLO") == 0  # nothing changed -> no text resent
    c2 = c.copy()
    c2.text(2, 5, "WORLD", YELLOW, BLUE)
    diff = r.render(c2)
    assert b"WORLD" in diff and b"HELLO" not in diff and b"\x1b[2J" not in diff
    assert len(diff) < 60


def test_renderer_never_writes_bottom_right_cell():
    r = Renderer(80, 24)
    c = Canvas(80, 24)
    c.text(79, 23, "Z", WHITE, BLUE)
    assert b"Z" not in r.render(c)


def test_plain_mode_has_no_escapes():
    r = Renderer(80, 24, "ascii", "plain")
    c = Canvas(80, 24)
    c.text(0, 0, "┌─ MENU ─┐", WHITE, BLUE)
    out = r.render(c)
    assert b"\x1b" not in out
    assert b"+- MENU -+" in out
    assert r.render(c) == b""  # unchanged screen is not reprinted


def test_charsets():
    assert to_ascii("┌─┐│█░♥…") == "+-+|#.H..."
    assert encode_text("┌─┐", "cp437") == b"\xda\xc4\xbf"
    assert encode_text("┌", "utf-8") == "┌".encode()
    assert encode_text("é→", "cp437") == b"\x82>"


def test_sgr_bright_uses_bold():
    from prodigy_revival.term.canvas import Attr
    from prodigy_revival.term.renderer import sgr

    assert sgr(Attr(YELLOW, BLUE)) == "\x1b[0;1;33;44m"
    assert sgr(Attr(YELLOW, BLUE, True)) == "\x1b[0;1;5;33;44m"
    assert sgr(Attr(YELLOW, BLUE), color=False) == "\x1b[0m"


async def test_telnet_negotiation_naws_ttype_and_iac_escape():
    got: dict = {}

    async def handler(reader, writer):
        t = TelnetTerminal(reader, writer)
        await t.negotiate(wait=2)
        got["size"] = (t.width, t.height)
        got["type"] = t.term_type
        got["data"] = await t.read()
        t.write(b"\xffX")
        await t.drain()
        await t.close()

    srv = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = srv.sockets[0].getsockname()[1]
    r, w = await asyncio.open_connection("127.0.0.1", port)
    buf = bytearray()

    async def until(needle: bytes) -> None:
        while needle not in buf:
            buf.extend(await asyncio.wait_for(r.read(64), 5))

    await until(bytes([IAC, DO, OPT_NAWS]))
    await until(bytes([IAC, DO, OPT_TTYPE]))
    w.write(bytes([IAC, WILL, OPT_NAWS, IAC, SB, OPT_NAWS, 0, 132, 0, 50, IAC, SE]))
    w.write(bytes([IAC, WILL, OPT_TTYPE]))
    await w.drain()
    await until(bytes([IAC, SB, OPT_TTYPE, 1, IAC, SE]))  # server asks for the terminal type
    w.write(bytes([IAC, SB, OPT_TTYPE, 0]) + b"SyncTERM" + bytes([IAC, SE]) + b"hi\xff\xff")
    await w.drain()
    await until(b"\xff\xffX")
    rest = bytes(buf)
    w.close()
    srv.close()
    await srv.wait_closed()
    assert got["size"] == (132, 50)
    assert got["type"] == "SyncTERM"
    assert got["data"] == b"hi\xff"
    assert b"\xff\xffX" in rest
