# Development

## Setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/tobrz/prodigy-classic-revival.git
cd prodigy-classic-revival
uv sync                               # creates .venv with dev tools
uv run prodigy-revival create-sysop   # data goes to ./data
uv run prodigy-revival serve
telnet localhost 2323
```

Set `LOG_FORMAT=text` and `LOG_LEVEL=DEBUG` in `.env` for readable logs while developing.

## Tests

```sh
uv run pytest                 # everything (about 25 s)
uv run pytest -m "not e2e"    # unit tests only
uv run ruff check .           # lint (includes Bandit security rules)
uv run ruff format --check .  # formatting (advisory)
```

What the suite covers:

| File | Covers |
|---|---|
| `test_terminal.py` | Key decoding, renderer diffing, charsets, plain mode, Telnet negotiation (NAWS, TTYPE, IAC escaping) |
| `test_accounts_community.py` | Registration, Argon2id, authentication, lockout, suspension, resets, mail delivery and isolation, drafts, limits, boards, unread tracking, 20 concurrent posters, moderation permissions, the shop, seeding, persistence across restarts |
| `test_providers.py` | News parsing, deduplication, feed failure, retention; NWS and Open-Meteo, geocoding, fallback and stale cache; TheSportsDB with failed days; Finnhub, Frankfurter, calculators; HTTP retries; cache expiry |
| `test_scheduler_games.py` | Leader election, job failure isolation, timeouts, manual triggers, migrations, maze generation, checkers rules and AI, blackjack |
| `test_e2e.py` | A real server on TCP ports with **all providers offline**: registration, bad passwords, live mail between two sessions, board posts seen by another member, navigation keys and commands, guest limits, **20 concurrent sessions**, SSH, sysop disconnect, connection limits, idle timeout, historical mode |

External APIs are never called by tests. `httpx.MockTransport` stands in for each provider, and the
end-to-end tests run with every provider returning errors, to prove the service keeps working.

`tests/termclient.py` is a scripted Telnet client built on the
[pyte](https://github.com/selectel/pyte) terminal emulator. It answers negotiation like a real
client, and tests read the emulated screen as text.

## Screenshots

```sh
uv run python scripts/screenshots.py      # writes docs/screenshots/*.png
```

This starts a real server, drives it over Telnet, and renders the emulated screen with Pillow.
Weather, sports and rates are fetched live; news uses a sample feed defined in the script.

## Database changes

1. Edit `src/prodigy_revival/db/models.py`.
2. Generate a migration:

   ```sh
   uv run alembic upgrade head          # bring ./data/dev-migrations.db to the current schema
   uv run alembic revision --autogenerate -m "describe change"
   ```

   (or write it by hand in `src/prodigy_revival/migrations/versions/`). Use batch operations
   (`op.batch_alter_table`) so SQLite can alter tables.
3. Review the generated file, run the tests (they migrate fresh databases), and commit both files.

Migrations must never drop member data. Add columns with defaults.

## Adding a screen

Subclass `Screen` (or `_AdminMenu` / a menu screen) in `ui/screens/`, draw with `new_frame()` and
the `kit` helpers, and return a `Nav` from `run()`. Register a JUMP word in `ui/navigator.py` if it
should be reachable directly. Screens must never block: use `await` for every service call.

## Adding a data provider

Add a class in `providers/` that uses `HttpClient` and `Store.cached_fetch`. Return normalized
dictionaries, raise `ProviderError` with a member-friendly message on failure, and `NotConfigured`
if a key is missing. Add settings to `config.py`, `.env.example` and `CONFIGURATION.md`, plus tests
with a mocked transport. Never fabricate a value to fill a gap.

## Dependencies

Runtime dependencies are declared in `pyproject.toml` and locked in `uv.lock`. The Docker build uses
`requirements.lock`, a hash-pinned export. After changing dependencies:

```sh
uv lock
uv export --no-dev --no-emit-project --format requirements-txt > requirements.lock
```

## Releasing

1. Update `__version__` in `src/prodigy_revival/__init__.py`, `version` in `pyproject.toml`, and
   `CHANGELOG.md`.
2. Commit, then tag and push: `git tag -a v0.2.0 -m "v0.2.0" && git push origin v0.2.0`.
3. The **Release** workflow tests, builds `linux/amd64` and `linux/arm64` images, pushes
   `ghcr.io/<owner>/prodigy-classic-revival:{0.2.0,0.2,latest}`, scans the image, and creates a
   GitHub release with the changelog section and a source bundle.

Versions follow [Semantic Versioning](https://semver.org/).
