# Architecture

Two Python 3.12 asyncio processes share one SQLite database and one code base:

- **`app`** (`prodigy-revival serve`): Telnet, SSH and the background data jobs.
- **`web`** (`prodigy-revival serve-web`): the graphical browser client. It runs no jobs.

Both call the same services, so all three interfaces share accounts, mail, boards, scores,
preferences and cached provider data. There are no other services to run.

```
    Browser (HTTPS via your proxy)        Telnet :2323                 SSH :2222
            │                                  │                           │
   ┌────────▼─────────┐                        │                           │
   │ web/server.py    │  JSON API, sessions,   │                           │
   │ aiohttp :8023    │  CSRF, CSP             │                           │
   │ web/static/*     │  640x480 EGA client    │                           │
   │ web/games.py     │  game state per tab    │                           │
   └────────┬─────────┘                        │                           │
            │ same services, same DB           │                           │
        ┌─────────▼─────────┐       ┌─────────▼─────────┐
        │ TelnetTerminal    │       │ QueueTerminal     │   net/terminal.py
        │ IAC negotiation   │       │ (asyncssh channel)│   net/server.py
        └─────────┬─────────┘       └─────────┬─────────┘
                  └────────────┬──────────────┘
                     ┌─────────▼──────────┐
                     │ Session            │  one per connection: KeyParser → keys,
                     │ Renderer, KeyParser│  Canvas → Renderer → bytes   ui/session.py
                     └─────────┬──────────┘
                     ┌─────────▼──────────┐
                     │ Navigator          │  screen stack, JUMP words, PATH, HELP, LOOK
                     │ Screens            │  ui/navigator.py, ui/screens/*
                     └─────────┬──────────┘
                               │ calls
   ┌───────────────────────────▼──────────────────────────────────────┐
   │ App: services                                                    │ app.py
   │  Accounts · Mail · Boards · Shop · Ads · Announcements · Scores  │ services/*
   │  News · Weather · Sports · Finance  (providers + cache)          │ providers/*
   │  Scheduler (leader-elected background jobs) · Hub (live sessions)│ scheduler.py
   └───────────────┬──────────────────────────────┬───────────────────┘
                   │ SQLAlchemy async (aiosqlite) │ httpx (paced, retried)
             ┌─────▼──────┐                 ┌─────▼──────────────────────┐
             │ SQLite WAL │                 │ RSS feeds, NWS, Open-Meteo,│
             │ /data      │                 │ TheSportsDB, Frankfurter…  │
             └────────────┘                 └────────────────────────────┘
```

## Layers

### Terminal (`term/`, `net/`)

- **`term/canvas.py`**: an in-memory grid of cells, each with a character and an attribute
  (16-color foreground, background, blink). Screens draw only onto a canvas; they never write escape
  codes.
- **`term/renderer.py`**: turns a canvas into bytes for one terminal. It compares the new canvas
  with the previous one and sends only changed runs, merging small gaps, so menus redraw with a few
  hundred bytes. It handles the character set (CP437, UTF-8, ASCII fallback), color or monochrome
  output, and a *plain* mode that sends no escape codes at all and reprints only changed lines. It
  never writes the bottom-right cell, to avoid a scroll.
- **`term/keys.py`**: decodes input bytes into keys: printable characters in the session's
  charset; CSI, SS3 and Linux-console sequences for arrows, Home/End, PgUp/PgDn, F1–F4 and Delete;
  CR, CRLF and CR NUL as one Enter; and a lone ESC after a 120 ms pause.
- **`net/terminal.py`**: `TelnetTerminal` runs the RFC 854 state machine, negotiates
  ECHO/SGA/BINARY, reads NAWS (window size) and TTYPE (terminal type), and doubles 0xFF on output.
  `QueueTerminal` adapts an SSH channel to the same interface.
- **`net/server.py`**: the listeners, global and per-IP connection limits, the SSH host key, and
  the per-connection lifecycle (sign-on → navigator → goodbye), with graceful shutdown.

### Browser client (`web/`)

- **`web/server.py`**: an aiohttp application. Every route is a thin adapter: it checks the
  session and role, calls the same service the terminal screen calls (`app.accounts`,
  `app.mail`, `app.boards`, `app.weather` ...), and returns JSON. It contains no business rules of
  its own. Highlights reuses the terminal's helpers for location, the latest final score and the
  market line, so both front pages say the same thing.
- **Sessions** are rows in `web_sessions` (migration 0002), keyed by the SHA-256 of the cookie
  token. A browser sign-on survives a restart of either container.
- **`web/games.py`** wraps the terminal game engines (maze generation, checkers move rules and AI,
  the trivia and word lists, blackjack hand values) in small state machines kept per browser
  session, for up to an hour of inactivity. Finished games record scores with the same
  `ScoreService`, so the high-score tables are shared.
- **`web/static/`** holds the client, which needs no build step: `index.html`, `style.css` (the
  EGA palette and the fixed 640×480 layout), `art.js` (original pixel art drawn on `<canvas>`:
  weather icons, section icons, ad pictures, products, cards) and `app.js` (router, screens,
  command bar, keyboard handling). The screen is scaled by a whole number on desktops for crisp
  pixels, and fitted to the width on phones.
- **Cross-process notification.** In-process events (the hub) don't reach the other container, so
  the terminal server checks signed-on members' unread counts every 15 seconds. Mail sent from the
  browser then lights NEW MAIL on Telnet and SSH screens. The browser polls `/api/me` every 30
  seconds for the same reason.

The terminal screens still produce canvases and consume keys and nothing else, so a further client
(a NAPLPS-style vector client or a native app) can be added the same way: as another adapter over
the services.

### UI (`ui/`)

- **`Session`**: per-connection state: member, terminal size, charset and color preferences,
  live/historical mode, the input pump with ESC timeout, idle timeouts, and notifications from other
  sessions (new mail, checkers invitations, disconnect).
- **`kit.py`**: reusable components: the frame (title bar, NEW MAIL indicator, ad panel, prompt
  line, command bar), numbered menus (single or two columns, with paging), a pager, line input with
  masking, the full-screen message editor, message boxes and confirmations.
- **`navigator.py`**: the screen stack. A screen returns a `Nav` (push, replace, back, home, menu,
  jump, path, look, help, logoff). JUMP words are a registry (some need a role), resolved by unique
  prefix. A screen that raises an exception shows an error box instead of dropping the call.
- **`screens/`**: one module per area. **`games/`**: game engines (maze generation and the
  first-person view; checkers rules and an alpha-beta opponent) that don't depend on the UI and are
  tested on their own.

### Services (`services/`)

Plain async classes that own all business rules: permissions, limits, sanitizing, numbering. Every
write goes through `Database.tx()`. Board post numbers are allocated by an atomic `UPDATE … SET next_number = next_number + 1`
inside the posting transaction (SQLite's write lock serializes it), so concurrent replies get unique
numbers. A unique index on (board, number) backs this up.

### Providers (`providers/`)

- **`base.py`**: `HttpClient` (descriptive User-Agent, timeouts, retries with back-off, at most 6
  requests in flight, per-host pacing for rate-limited APIs, response size cap) and `Store`, a
  database cache with expiry. `cached_fetch` returns fresh data, or fetches; if the fetch fails, it
  returns the last cached value flagged **stale**, and only raises if there was never any data.
  Provider health (last success, consecutive failures, last error) is recorded for the SysOp screens.
- **`news.py`**: feed sources live in the database. Every feed is fetched concurrently and parsed
  with feedparser. Summaries are reduced to plain text. Stories are deduplicated by link and by
  normalized headline across sources, then expired after `NEWS_RETENTION_DAYS`.
- **`weather.py`**: location resolution (ZIP, coordinates, city) with a long cache; NWS (points →
  forecast, nearest station observation, alerts) or Open-Meteo, chosen automatically, with fallback.
- **`sports.py`**: TheSportsDB per league and day. A day that failed is stored as *unknown*, not as
  *no games*.
- **`finance.py`**: Finnhub or Alpha Vantage quotes (only with a key), Frankfurter rates, and
  calculator math.

### Background jobs (`scheduler.py`)

Jobs (news, weather, sports, finance, cleanup) run on intervals in their own tasks, with timeouts,
so they never block a session. Before running, an instance must hold a **lease** row in
`scheduler_locks`, renewed every loop and expiring after 90 seconds. With several instances on one
database, exactly one runs the jobs, and another takes over if it dies. A sysop can trigger any job
immediately. Weather refresh pre-warms the default location and members' recently used places;
sessions also fetch on demand through the same cache.

### Data (`db/`, `migrations/`)

SQLAlchemy 2.0 models (members, login events, mail, boards/topics/posts/reads, feed sources,
news items, cache, provider health, announcements, ads, products, cart, orders, high scores, audit
log, settings, scheduler locks). SQLite runs in WAL mode with a busy timeout. Alembic migrations
are part of the package and run at every start-up, so upgrades never need a manual step.

### Content (`content/`)

YAML for the initial boards, fictional ads, the fictional catalog, trivia and words, the bundled
feed list, and historical-mode material. It is seeded once into an empty database; after that the
database is the source of truth.

## Concurrency model

Everything is one event loop. CPU-heavy work (Argon2 hashing, limited to two at a time) runs in
threads. Each session is one task, and blocking is never allowed in a screen. SQLite serializes
writers; transactions are short, and the busy timeout covers bursts. 20+ concurrent sessions are
tested in CI, and the resource figures are in INSTALL.md.

## Configuration

`config.py` defines one `Settings` object (pydantic-settings) loaded from the environment and `.env`,
with validation. Runtime-changeable settings (default mode, guest access, featured game, MOTD) live
in the `settings` table.
