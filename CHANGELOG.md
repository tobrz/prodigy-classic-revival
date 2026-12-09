# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed
- Installation builds the image from source (`docker compose up -d --build`); prebuilt GHCR images are not published for now.

## [0.1.0] - 2026-12-09

First public release.

### Added
- Telnet (2323) and SSH (2222) servers with Telnet option negotiation (NAWS, TTYPE, SGA, ECHO,
  BINARY), CP437, UTF-8 and ASCII output, plain (no-ANSI) mode, and differential screen updates.
- A Prodigy-inspired 80×25 interface: title bar, NEW MAIL indicator, ad panel, command bar (NEXT,
  BACK, MENU, JUMP, HELP, PATH, LOOK, EXIT), JUMP words and per-member PATH.
- Membership: period-style member IDs, registration, Argon2id passwords, lockout and throttling,
  guest access, forced password change after a reset.
- Today's Highlights with live headlines, weather, a recent final score, currency rates, a
  featured discussion, the featured game, mail status and announcements.
- News from configurable RSS/Atom feeds (NPR, BBC and NASA by default), with deduplication,
  retention, staleness and health tracking.
- Weather from the National Weather Service and Open-Meteo, with ZIP/city lookup, alerts, and
  saved places.
- Sports scores and schedules from TheSportsDB (free sample tier, or premium key for full data
  and standings).
- Markets: ECB currency rates and a converter, optional Finnhub/Alpha Vantage quotes and
  watchlists, and loan and savings calculators.
- Message Center: inbox, compose, reply, forward, sent, drafts, delete, search, directory, limits.
- Fifteen bulletin boards with numbered notes, unread tracking, search, pins, closed topics,
  moderation and member profiles.
- A shopping simulation: eight departments of fictional products, a cart and simulated orders.
- Games: The Midnight Labyrinth, trivia, a daily challenge, hangman, word scramble, blackjack, and
  checkers (computer or member vs. member), with high scores.
- Fictional advertisements with LOOK pages; member services; a SysOp area; an audit log.
- Live and historical (1990) modes.
- Background scheduler with leader election; cached providers that fall back to stale data.
- Docker image (non-root, read-only), compose files, health check, backup command, migrations.
- Test suite with mocked providers and end-to-end Telnet/SSH tests, including 20 concurrent
  sessions.

[Unreleased]: https://github.com/tobrz/prodigy-classic-revival/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/tobrz/prodigy-classic-revival/releases/tag/v0.1.0
