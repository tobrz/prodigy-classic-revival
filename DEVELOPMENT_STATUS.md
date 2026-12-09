# Development status

_Last updated: 2026-12-09 · version 0.2.0_

## Completed and tested

| Area | Status | Tested by |
|---|---|---|
| Telnet server and negotiation (NAWS, TTYPE, SGA, ECHO, BINARY, IAC escaping) | Done | `test_terminal.py`, `test_e2e.py` |
| SSH terminal (asyncssh, in-app sign-on, persisted host key) | Done | `test_e2e.py::test_ssh_session` |
| ANSI rendering engine (diff updates, CP437/UTF-8/ASCII, plain mode, 24/25 rows) | Done | `test_terminal.py` |
| Sign-on, registration, member IDs, Argon2id, lockout, throttling, guest | Done | unit + e2e |
| Navigation (NEXT/BACK/MENU/JUMP/HELP/PATH/LOOK/EXIT, Home, ESC, arrows) | Done | e2e |
| Today's Highlights (live, auto-refresh) | Done | e2e, manual |
| News (RSS/Atom, dedupe, retention, health, stale marking) | Done | mocked providers |
| Weather (NWS, Open-Meteo, ZIP/city, alerts, saved places, fallback) | Done | mocked providers, live manual check |
| Sports (TheSportsDB scores/schedules; standings with premium key) | Done, free-tier limits documented | mocked providers, live manual check |
| Finance (ECB rates, converter, calculators; Finnhub/Alpha Vantage quotes and watchlists) | Done; quotes need a key | mocked providers |
| Message Center (all folders, reply, forward, drafts, search, limits, live NEW MAIL) | Done | unit + e2e |
| Bulletin boards (topics, numbering, unread, search, moderation, profiles) | Done | unit (incl. 20 concurrent posters) + e2e |
| Shopping simulation | Done | unit + manual |
| Games: maze, trivia, daily, hangman, scramble, blackjack, checkers (AI + member vs member), high scores | Done | engine units + manual |
| Advertising (rotation, LOOK pages, admin) | Done | e2e (LOOK), manual |
| Member services, SysOp area, audit log | Done | e2e + manual |
| Live / historical modes | Done | e2e |
| Background scheduler with leader election | Done | unit |
| Docker image, compose, health check, backup command, migrations | Done | deployed and restarted on a test VM; CI smoke test |
| Documentation, screenshots | Done | |
| Graphical browser client (sign-on, Highlights, news, weather, sports, markets, mail, boards, shop, all games, ads, member services, sysop basics) | Done | `test_web.py`, screenshot review at desktop and phone sizes |
| Browser sessions (hashed tokens, CSRF, Origin check, CSP, idle/absolute expiry) | Done | `test_web.py` |
| Cross-interface sharing: Telnet → browser → SSH → Telnet → browser, browser mail → Telnet NEW MAIL | Done | `test_web.py::test_cross_interface_workflow` |
| Richer ANSI artwork (sign-on sky and emblem, inset titles, ad pictures) | Done | terminal screenshots |
| CI: tests, lint, dependency audit, image build and scan, multi-arch release | Written | Not yet run: GitHub Actions is unavailable on the account (billing lock) |

## Test results (x86-64 Linux, Python 3.12, in a throwaway container)

```
74 passed in ~2.5 min   (uv run pytest; includes 11 browser tests)
ruff check: clean
```

## Deployment verification (x86-64 Linux VM, Docker 29)

- `docker compose up -d` → healthy in about 15 s; sysop created with `create-sysop`.
- Sign-on over Telnet from another machine shows live NWS weather, NFL finals, ECB rates and
  headlines.
- `docker compose down && docker compose up -d`: members and content preserved.
- 25 simultaneous remote Telnet sessions browsing five areas each: all succeeded in about 20 s,
  86 MiB RAM, negligible CPU.
- 0.2.0 upgrade in place: backup taken, image retagged for rollback, migration 0002 applied,
  existing members kept. `app` and `web` both healthy; a browser sign-on shows live NWS weather,
  NFL finals, ECB rates and headlines.

## In progress / remaining

- Published container images: the release workflow can't run until GitHub Actions is available on
  the account. Install from source (`docker compose up -d --build`).

## Known limitations

- Telnet is unencrypted by nature; use SSH for anything sensitive.
- The TheSportsDB free tier gives only a sample of games and no standings (stated on screen).
- Stock quotes need a free API key; Alpha Vantage's free tier allows only 25 calls a day.
- Open-Meteo's free API is for non-commercial use.
- Rate limiters are per process and reset on restart (lockouts persist).
- Multiplayer is limited to checkers challenges (terminal only) and the shared community features.
- The browser's SysOp area covers members, announcements, health and the audit log; the rest is in
  the terminal SysOp area.
- Browser game state is held in the web process's memory, so a restart of `web` ends a game in
  progress (scores already recorded are kept).
- SQLite only; several instances can share one database file on one host, but not across a network.

## Known bugs

- None open.

## Ideas for the future

- A NAPLPS-style vector renderer for the browser client.
- Live member-vs-member checkers in the browser.
- More multiplayer games (live trivia rounds, a shared maze race).
- Optional PostgreSQL support for large installations.
- Offline-message ("chat") paging between members online at the same time.
- Translations of the interface.
