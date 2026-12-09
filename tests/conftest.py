from __future__ import annotations

import asyncio
import socket
import sys
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from prodigy_revival.app import App
from prodigy_revival.config import Settings
from prodigy_revival.net.server import Server

FIXTURES = Path(__file__).parent / "fixtures"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_settings(tmp: Path, **kw) -> Settings:
    base = dict(data_dir=tmp, bind_host="127.0.0.1", telnet_port=free_port(), ssh_port=free_port(),
                log_level="WARNING", log_format="text", default_location="53703", session_timeout=120,
                login_timeout=120, admin_username="SYSOP01A")
    base.update(kw)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg]


def offline_transport() -> httpx.MockTransport:
    """Every external API is 'down': the service must keep working without them."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    return httpx.MockTransport(handler)


Router = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
async def app(settings: Settings):
    a = App(settings, transport=offline_transport())
    a.http.min_interval = 0
    a.http.host_interval = {}
    a.http.backoff = 0
    await a.startup(run_jobs=False)
    yield a
    await a.shutdown()


@pytest.fixture
async def running(tmp_path: Path):
    """A real server listening on TCP ports, with all external providers offline."""
    st = make_settings(tmp_path)
    a = App(st, transport=offline_transport())
    a.http.min_interval = 0
    a.http.host_interval = {}
    a.http.backoff = 0
    await a.startup(run_jobs=False)
    await a.accounts.register("System Operator", "sysop-password-1", role="sysop", member_id="SYSOP01A")
    srv = Server(a)
    await srv.start()
    yield a, srv
    await srv.stop(grace=1)
    await a.shutdown()


async def sign_on(port: int, member_id: str, password: str, rows: int = 25):
    from termclient import TermClient

    c = await TermClient(rows=rows).connect("127.0.0.1", port)
    await c.wait_for("Member ID", 10)
    await c.line(member_id)
    await c.line(password)
    await c.wait_for("SIGN-ON COMPLETE", 15)
    await c.send(" ")
    await c.wait_for("TODAY'S HIGHLIGHTS", 20)
    await c.settle(0.3)
    return c


async def wait_until(pred, timeout: float = 5.0) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        if pred():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("condition not met in time")
