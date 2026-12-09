# Prodigy Classic Revival

**Connect with a terminal program in 2026 and get the feel of the Prodigy online service of 1990,
with today's news, weather, sports and markets.**

Prodigy Classic Revival is a self-hosted, multi-user online service that you reach over **Telnet**
or **SSH**. It reinterprets the look and navigation of the early-1990s Prodigy service in an 80×25
ANSI text screen: a cyan title bar, blue pages, an advertising panel, and the command bar along the
bottom (NEXT, BACK, MENU, JUMP, HELP, PATH, LOOK, EXIT). Behind that sits a working community with
member accounts, private mail, bulletin boards, games, and a shopping simulation. The information is
live and comes from free, legitimate data sources.

> **Independent project.** This is a non-commercial community recreation. It is not affiliated with,
> endorsed by, or sponsored by Prodigy Services Company, IBM, Sears, or any successor or trademark
> holder. It contains no original Prodigy software, artwork, fonts, or content. See
> [HISTORICAL_ACCURACY.md](HISTORICAL_ACCURACY.md) and the [legal notes](#legal-and-trademark-notes).

![Today's Highlights](docs/screenshots/02-highlights.png)

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Quick start (Docker)](#quick-start-docker)
- [Connecting](#connecting)
- [Configuration](#configuration)
- [Data providers](#data-providers)
- [Administration](#administration)
- [Backup and restore](#backup-and-restore)
- [Security](#security)
- [Historical background](#historical-background)
- [Documentation](#documentation)
- [Contributing](#contributing) and [License](#license)

## Features

| Area | What works |
|---|---|
| **Sign-on** | Opening screen, a Prodigy-style member ID (`ABCD12A`), password, new-member registration, optional guest access, lockout after repeated failures |
| **Today's Highlights** | The landing page: date, top stories, local weather, a recent final score, currency rates, a featured discussion, the featured game, new-mail notice, announcements, rotating ads; refreshes every minute |
| **News** | National, World, Business, Technology, Science, Entertainment, Sports and Local desks, fed by configurable RSS/Atom feeds. Deduplicated, cached and attributed, with staleness shown. Only the headline and the summary the feed provides are displayed. |
| **Weather** | Current conditions, forecast and alerts. National Weather Service for the US, Open-Meteo worldwide. ZIP code or city lookup, saved places, source and observation time on every screen. |
| **Sports** | NFL, NBA, NHL, MLB, college football and basketball scores and schedules from TheSportsDB, plus standings with a premium key. Coverage limits are stated on screen, and scores are never invented. |
| **Markets** | Currency rates (European Central Bank, via Frankfurter) need no key. Stock quotes, indices and watchlists need a free Finnhub or Alpha Vantage key, and the delay is labelled. Loan and savings calculators. |
| **Message Center** | Inbox, compose, send, reply, forward, sent, drafts, delete, search, member directory, and a live NEW MAIL indicator; mailbox limits and send rate limits |
| **Bulletin boards** | 15 boards, topics and numbered replies, unread markers, search, pinned and closed topics, moderator tools, member profiles |
| **Shopping** | A *simulated* catalog: 8 departments of fictional period products, a cart, and simulated orders. No payments, ever. |
| **Games** | *The Midnight Labyrinth* (an original first-person maze adventure), trivia, a daily challenge, hangman, word scramble, blackjack, and checkers against the computer or another member, with persistent high scores |
| **Advertising** | Fictional period ads in the ad panel; LOOK opens each ad's page. Only an aggregate view count is kept, with no per-member tracking. |
| **Member services** | Account information, password and display-name changes, preferred location, terminal settings (charset, color, size), login history, PATH editor, announcements, service statistics |
| **SysOp** | Terminal admin area: members (reset, suspend, roles, unlock, disconnect), boards, news sources, provider health, announcements, ads, sessions, the audit log, service settings, on-demand refreshes |
| **Modes** | **Live** (default) and **Historical**, a 1990 simulation with clearly labelled retrospectives, period announcements and a shifted date |
| **Terminals** | Telnet negotiation (NAWS, TTYPE, SGA, ECHO, BINARY); CP437, UTF-8 and pure ASCII; a no-color plain mode for vintage machines; arrow, Home, ESC and function keys; resize handling; differential redraws |
| **Operations** | Docker image (non-root, read-only filesystem), health check, structured JSON logs, migrations on start, scheduler leader election, graceful shutdown |

## Screenshots

These are genuine captures of the running application, produced by
[`scripts/screenshots.py`](scripts/screenshots.py) through a real Telnet session. Weather, sports and
currency data were live when captured. The news screens use a sample feed written for this project,
so the repository does not redistribute other publishers' text.

| | |
|---|---|
| ![Sign-on](docs/screenshots/01-sign-on.png) | ![Service directory](docs/screenshots/03-directory.png) |
| Sign-on | Service directory |
| ![News](docs/screenshots/04-news.png) | ![Weather](docs/screenshots/05-weather.png) |
| A news story | Weather (National Weather Service) |
| ![Sports](docs/screenshots/06-sports.png) | ![Markets](docs/screenshots/07-markets.png) |
| Scoreboard | Markets (no stock key configured) |
| ![Mail](docs/screenshots/08-mail.png) | ![Boards](docs/screenshots/09-boards.png) |
| Message Center | Bulletin boards |
| ![Shopping](docs/screenshots/10-shopping.png) | ![Maze](docs/screenshots/12-maze.png) |
| Shopping (simulated) | The Midnight Labyrinth |

## Quick start (Docker)

You need Docker with the Compose plugin on Linux (amd64 or arm64), macOS or Windows.

```sh
git clone https://github.com/tobrz/prodigy-classic-revival.git
cd prodigy-classic-revival
cp .env.example .env            # optional: edit the service name, time zone, location, keys
docker compose up -d
docker compose exec app prodigy-revival create-sysop    # choose the administrator password
telnet localhost 2323
```

That's all. `compose.yaml` pulls `ghcr.io/tobrz/prodigy-classic-revival:latest`; use `IMAGE_TAG=0.1.0`
in `.env` to pin a release, or `docker compose up -d --build` to build from source. Accounts, mail,
boards and settings live in the `prodigy-data` volume and survive upgrades and restarts.
[INSTALL.md](INSTALL.md) covers bind mounts, an automatic first-run sysop, upgrades, and running
without Docker.

## Connecting

| Client | Command |
|---|---|
| Telnet (any OS) | `telnet your-host 2323` |
| SSH (encrypted) | `ssh -p 2222 anyname@your-host`. There is no SSH password: the service's own sign-on screen appears inside the encrypted channel. |
| SyncTERM / NetRunner | Telnet to `your-host:2323`. CP437 line drawing is detected automatically. |
| PuTTY | Connection type Telnet, port 2323 (or SSH, port 2222); set the window to 80×25. |
| Windows Terminal / Linux / macOS | `telnet` or `ssh` as above. On macOS, `brew install telnet` if needed. |
| Vintage computers | Any Telnet-capable machine or Wi-Fi modem. Choose *Terminal settings → plain* for no ANSI codes, and ASCII if box characters look wrong. |

At the **Member ID** prompt, type your ID, or `NEW` to join, or `GUEST` to look around (if enabled).
Then use number keys to pick menu items and the command bar letters: **N**ext, **B**ack (or ESC),
**M**enu, **J**ump (type a word such as `WEATHER`, `MAIL`, `SPORTS` or `MAZE`), **H**elp, **P**ath, **L**ook (at the ad),
and **E**xit. Home returns to Highlights.

## Configuration

Everything is set through environment variables (`.env`), and every one is optional. The full
reference is [CONFIGURATION.md](CONFIGURATION.md); the most common settings are:

| Variable | Default | Purpose |
|---|---|---|
| `SERVICE_NAME` | `PRODIGY CLASSIC REVIVAL` | Name in the title bar |
| `TIMEZONE` | `America/Chicago` | Times shown to members |
| `TELNET_PORT` / `SSH_PORT` | `2323` / `2222` | Host ports |
| `DEFAULT_LOCATION` | `53703` | Weather location for new members (ZIP or "City, Country") |
| `ENABLE_GUEST_ACCESS` / `ENABLE_REGISTRATION` | `true` | Who can come in |
| `DEFAULT_MODE` | `live` | `live` or `historical` |
| `FINANCE_PROVIDER` + key | `none` | `finnhub` or `alphavantage` for stock quotes |
| `NWS_USER_AGENT` | built-in | Contact string the National Weather Service asks API users for |

## Data providers

| Data | Provider | Key? | Notes |
|---|---|---|---|
| News | RSS/Atom feeds (default list: NPR, BBC, NASA) | No | Edit in SysOp → News sources, or with `NEWS_FEEDS_FILE`. Headlines and feed summaries only, with source and link. |
| Weather (US) | [National Weather Service API](https://www.weather.gov/documentation/services-web-api) | No | Observations, forecasts, alerts |
| Weather (world) | [Open-Meteo](https://open-meteo.com/) | No | Free for non-commercial use; also the US fallback |
| Geocoding | [Zippopotam.us](https://www.zippopotam.us/) (ZIP), Open-Meteo geocoding (cities) | No | Cached 30 days |
| Sports | [TheSportsDB](https://www.thesportsdb.com/) | Free public key `123` | The free tier returns only a **sample** of each day's games, and the screen says so. A premium key gives full schedules, live scores and standings. |
| Currencies | [Frankfurter](https://frankfurter.dev/) (ECB reference rates) | No | Daily rates |
| Stocks | [Finnhub](https://finnhub.io/) or [Alpha Vantage](https://www.alphavantage.co/) | Yes (free tiers) | Without a key, the markets page says quotes are not configured |

When a provider fails, the service keeps showing the last good data and marks it **NOT CURRENT**, or
explains that the information is unavailable. It never invents numbers.
[CONFIGURATION.md](CONFIGURATION.md#data-providers) explains each provider's terms and limits.

## Administration

Create the first administrator with `docker compose exec app prodigy-revival create-sysop`. There
are no default credentials. Then sign on and **JUMP: SYSOP**. Command-line tools cover the rest:

```sh
docker compose exec app prodigy-revival list-members
docker compose exec app prodigy-revival reset-password ABCD12A    # prints a one-time temporary password
docker compose exec app prodigy-revival set-role ABCD12A moderator
docker compose exec app prodigy-revival backup                    # snapshot to /backups
```

See [ADMINISTRATION.md](ADMINISTRATION.md).

## Backup and restore

```sh
docker compose exec app prodigy-revival backup         # online, consistent SQLite snapshot
docker compose cp app:/backups ./backups-$(date +%F)   # copy it off the host
```

To restore, stop the service, copy the snapshot over `/data/prodigy.db` and start it again.
[ADMINISTRATION.md](ADMINISTRATION.md#backup-and-restore) gives the exact steps.

## Security

**Telnet is not encrypted.** Member IDs, passwords and messages cross the network in clear text, as
they did in 1990. For anything beyond a private network, offer **SSH (port 2222)** and tell members
to use it. You can also bind Telnet to localhost or a VPN with `TELNET_BIND=127.0.0.1`.

The service uses:

- Argon2id password hashing.
- Per-account lockout and per-address throttling.
- Connection limits, both global and per IP.
- Idle and login timeouts.
- Removal of control and escape sequences from member text.
- Role-based admin access with an audit log.
- A non-root, read-only, capability-free container.

No admin interface is exposed on the network. Read [SECURITY.md](SECURITY.md) before you open the
service to the Internet.

## Historical background

Prodigy began on 13 February 1984 as Trintex, a venture of IBM, Sears and CBS (CBS withdrew in
1986). The service launched in Atlanta, Hartford and San Francisco in 1988 and nationwide on
6 September 1990. It was graphical from the start: its own client software drew NAPLPS color
graphics, ad banners ran along the bottom of many screens, and a toolbar moved members through the
service. The front page was *Highlights*. For a flat monthly fee, Prodigy offered news, weather,
sports, shopping, moderated bulletin boards, electronic mail and games such as *MadMaze*, and by 1990
it was one of the largest consumer online services. The original "Prodigy Classic" service closed on
1 October 1999.

Standard terminal clients cannot speak Prodigy's protocol, so this project interprets the design in
ANSI/ASCII text. [HISTORICAL_ACCURACY.md](HISTORICAL_ACCURACY.md) separates what is documented from
what is design interpretation, lists the sources, and explains the differences. The rendering layer
is separate from the screens, so a graphical client could be added later
([ARCHITECTURE.md](ARCHITECTURE.md)).

## Documentation

| Document | Contents |
|---|---|
| [INSTALL.md](INSTALL.md) | Installation, upgrades, running without Docker, troubleshooting |
| [CONFIGURATION.md](CONFIGURATION.md) | Every setting and every data provider |
| [ADMINISTRATION.md](ADMINISTRATION.md) | SysOp tasks, moderation, backups, restore |
| [SECURITY.md](SECURITY.md) | Threat model, hardening, reporting vulnerabilities |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the pieces fit together |
| [DEVELOPMENT.md](DEVELOPMENT.md) | Local setup, tests, releases |
| [HISTORICAL_ACCURACY.md](HISTORICAL_ACCURACY.md) | Sources, verified facts, interpretation |
| [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) | What is done, known limitations, test results |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

## Contributing

Bug reports, terminal compatibility notes, historical corrections (with sources) and pull requests
are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Legal and trademark notes

- "Prodigy" is used only to describe the historical service this project pays tribute to. The
  project makes no claim to the name and is not endorsed by any owner of it. If you run a public
  instance, consider setting your own `SERVICE_NAME`.
- All screens, ads, products, games, trivia and historical retrospectives are original works written
  for this project. Every company and product in the ads and the catalog is fictional.
- No original Prodigy client software, NAPLPS artwork, fonts, logos or extracted assets are included
  or needed.
- News is shown as headline, provider summary and link, with attribution, as each feed publishes it.
  Operators are responsible for honoring the terms of the feeds and APIs they configure.

## License

[MIT](LICENSE) © The Prodigy Classic Revival contributors.
