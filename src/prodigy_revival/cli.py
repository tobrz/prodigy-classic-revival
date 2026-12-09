"""Command line: serve, migrate, create-sysop, reset-password, list-members, healthcheck."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import getpass
import logging
import signal
import socket
import sys
import time
from pathlib import Path

from . import __version__
from .config import Settings

log = logging.getLogger("prodigy_revival")


async def _serve(settings: Settings) -> None:
    from .app import App
    from .net.server import Server

    app = App(settings)
    await app.startup()
    app.started_at = time.time()
    server = Server(app)
    await server.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    log.info("service ready", extra={"version": __version__, "service": settings.service_name})
    await stop.wait()
    log.info("shutting down")
    await server.stop()
    await app.shutdown()
    log.info("stopped")


async def _serve_web(settings: Settings) -> None:
    from .app import App
    from .web.server import WebServer

    app = App(settings)
    await app.startup(run_jobs=False)  # the terminal service runs the data refresh jobs
    app.started_at = time.time()
    server = WebServer(app)
    await server.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)
    log.info("web service ready", extra={"version": __version__, "port": settings.web_port})
    await stop.wait()
    await server.stop()
    await app.shutdown()


async def _with_app(settings: Settings, fn):
    from .app import App

    app = App(settings)
    await app.startup(run_jobs=False)
    try:
        return await fn(app)
    finally:
        await app.shutdown()


def _read_password(args) -> str:
    if args.password_file:
        return Path(args.password_file).read_text(encoding="utf-8").strip()
    if not sys.stdin.isatty():
        return sys.stdin.readline().strip()
    while True:
        a = getpass.getpass("New sysop password: ")
        b = getpass.getpass("Again: ")
        if a == b:
            return a
        print("Passwords did not match.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="prodigy-revival", description="Prodigy Classic Revival online service")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="run the service (default)")
    sub.add_parser("serve-web", help="run the graphical browser front end")
    sub.add_parser("migrate", help="apply database migrations")
    cs = sub.add_parser("create-sysop", help="create the administrator account (ADMIN_USERNAME)")
    cs.add_argument("--password-file", help="read the password from a file instead of prompting")
    cs.add_argument("--name", default="System Operator")
    rp = sub.add_parser("reset-password", help="issue a temporary password for a member")
    rp.add_argument("member_id")
    sr = sub.add_parser("set-role", help="change a member's role")
    sr.add_argument("member_id")
    sr.add_argument("role", choices=["member", "moderator", "sysop"])
    sub.add_parser("list-members", help="list members")
    bk = sub.add_parser("backup", help="write a consistent snapshot of the database")
    bk.add_argument("dest", nargs="?", default="/backups", help="directory (default /backups)")
    hcp = sub.add_parser("healthcheck", help="exit 0 if the service answers")
    hcp.add_argument("--web", action="store_true", help="check the browser front end instead")
    args = p.parse_args(argv)

    settings = Settings()  # type: ignore[call-arg]
    from .logsetup import setup

    setup(settings.log_level, settings.log_format if args.cmd in (None, "serve", "serve-web") else "text", settings.log_dir)
    cmd = args.cmd or "serve"

    if cmd == "serve":
        asyncio.run(_serve(settings))
        return 0
    if cmd == "serve-web":
        asyncio.run(_serve_web(settings))
        return 0
    if cmd == "migrate":
        from .db import Database

        Database(settings.db_url, settings.sync_db_url).migrate()
        print("Database is up to date.")
        return 0
    if cmd == "backup":
        import sqlite3

        if not settings.db_url.startswith("sqlite"):
            print("backup supports the default SQLite database; use your database's own tools otherwise.")
            return 1
        src = settings.sync_db_url.removeprefix("sqlite:///")
        dest_dir = Path(args.dest)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"prodigy-{time.strftime('%Y%m%d-%H%M%S')}.db"
        with sqlite3.connect(src) as a, sqlite3.connect(dest) as b:
            a.backup(b)  # SQLite online backup API: safe while the service is running
        key = Path(settings.data_dir) / "ssh_host_ed25519_key"
        if key.exists():
            (dest_dir / "ssh_host_ed25519_key").write_bytes(key.read_bytes())
            (dest_dir / "ssh_host_ed25519_key").chmod(0o600)
        print(f"Backup written to {dest}")
        return 0
    if cmd == "healthcheck" and args.web:
        import urllib.request

        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{settings.web_port}/healthz", timeout=5) as r:
                ok = r.status == 200
        except OSError:
            ok = False
        print("healthy" if ok else "unhealthy")
        return 0 if ok else 1
    if cmd == "healthcheck":
        port = settings.telnet_port if settings.enable_telnet else settings.ssh_port
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
                sock.settimeout(5)
                data = sock.recv(16)
            ok = bool(data)
        except OSError:
            ok = False
        print("healthy" if ok else "unhealthy")
        return 0 if ok else 1
    if cmd == "create-sysop":
        async def go(app):
            existing = await app.accounts.get(settings.admin_username)
            if existing is not None:
                print(f"{settings.admin_username} already exists. Use reset-password to issue a new password.")
                return 1
            pw = _read_password(args)
            try:
                m = await app.accounts.register(args.name, pw, role="sysop", member_id=settings.admin_username)
            except ValueError as e:
                print(f"Error: {e}")
                return 1
            from .services.catalog import seed_welcome

            await seed_welcome(app.db, m)
            print(f"Sysop account {m.member_id} created. Sign on with that member ID.")
            return 0

        return asyncio.run(_with_app(settings, go))
    if cmd == "reset-password":
        async def go(app):
            try:
                temp = await app.accounts.admin_reset_password("console", args.member_id)
            except ValueError as e:
                print(f"Error: {e}")
                return 1
            print(f"Temporary password for {args.member_id.upper()}: {temp}")
            print("The member must choose a new password at next sign-on.")
            return 0

        return asyncio.run(_with_app(settings, go))
    if cmd == "set-role":
        async def go(app):
            m = await app.accounts.get(args.member_id)
            if m is None:
                print("No such member.")
                return 1
            await app.accounts.update(m.id, actor="console", role=args.role)
            print(f"{m.member_id} is now {args.role}.")
            return 0

        return asyncio.run(_with_app(settings, go))
    if cmd == "list-members":
        async def go(app):
            for m in await app.accounts.search("", 100000):
                print(f"{m.member_id:<10} {m.role:<10} {m.status:<10} {m.display_name}")
            return 0

        return asyncio.run(_with_app(settings, go))
    p.print_help()
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
