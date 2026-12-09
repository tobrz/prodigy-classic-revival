# CLAUDE.md

Guidance for AI coding assistants working in this repository.

- Read ARCHITECTURE.md first. Screens draw on a `Canvas` via `ui/kit.py`; never write escape codes
  directly. Business rules live in `services/`, network data in `providers/`.
- Never fabricate live data (news, weather, scores, prices). Missing data is shown as unavailable
  or stale.
- Tests must not touch the network: use `httpx.MockTransport` (see `tests/conftest.py`).
  Run `uv run ruff check . && uv run pytest` before committing.
- Schema changes need an Alembic migration (see DEVELOPMENT.md); `uv run alembic check` must report
  no drift.
- Dependency changes: `uv lock` and regenerate `requirements.lock`
  (`uv export --no-dev --no-emit-project --format requirements-txt > requirements.lock`).
- No proprietary Prodigy assets, real advertisers or third-party article text in the repo.
- No secrets, personal data, internal hostnames, databases or logs in commits.
- Keep DEVELOPMENT_STATUS.md and CHANGELOG.md current with each change.
- Commit and push after every meaningful change.
