# Contributing

Thanks for helping keep the 1990 online experience alive.

## Ways to help

- **Terminal compatibility reports**: which client, OS or vintage machine; what worked; what
  looked wrong (a screenshot helps).
- **Historical corrections**: please include a source (a period magazine, manual, screenshot or
  archive link). See [HISTORICAL_ACCURACY.md](HISTORICAL_ACCURACY.md) for how we separate documented
  facts from interpretation.
- **Data providers**: free, legal, documented sources, especially for sports and markets.
- **Content**: trivia questions, words, fictional period ads and catalog items, all original or
  appropriately licensed.
- **Code**: bug fixes, games, accessibility, translations.

## Ground rules

1. **No proprietary assets.** Don't submit Prodigy software, NAPLPS art, logos, fonts, original
   screens or ad copy, or any text you didn't write or don't have rights to. Fictional advertisers
   and products only.
2. **Never fabricate live data.** If a provider has no data, show that clearly.
3. **Respect provider terms.** Use only official APIs and feeds, within their terms and rate
   limits. No scraping that the site disallows, and no paywall workarounds.
4. **Keep it deployable.** `docker compose up -d` must still produce a working service with no keys.
5. **No secrets or personal data in commits**: no `.env`, databases, logs, keys or internal
   hostnames.

## Workflow

1. Open an issue first for anything bigger than a small fix.
2. Fork, branch from `main`, and make focused commits.
3. Run `uv run ruff check . && uv run pytest` and keep them green; add tests for new behavior
   (mock external APIs with `httpx.MockTransport`).
4. Update the docs and `CHANGELOG.md` (under *Unreleased*) when behavior or configuration changes.
5. Open a pull request describing what changed and how you tested it, including which terminal
   clients you tried for UI changes.

## Style

- Python 3.12, async throughout, type hints, Ruff-clean (line length 120).
- Screens draw through `ui/kit.py` components so every page keeps the same look.
- Member-visible text: short, friendly, period voice, and honest about limitations.

## Code of conduct

Be kind and patient; assume good faith; no harassment. Maintainers may remove comments or contributors
that make the project unwelcoming.

By contributing, you agree that your contributions are licensed under the MIT License.
