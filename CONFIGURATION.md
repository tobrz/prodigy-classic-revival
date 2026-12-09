# Configuration

All settings are environment variables. With Docker Compose, put them in `.env` beside
`compose.yaml` ([`.env.example`](.env.example) lists them all with comments). Every setting is
optional: with none at all, the service starts with safe defaults and the free, no-key data sources.
Variable names are case-insensitive. Changes take effect at the next start
(`docker compose up -d --build`).

A few things can also be changed **while the service is running**, from *SysOp → Service settings*:
the default information mode, guest access, the featured game, and the message of the day. News
sources are managed from *SysOp → News sources*.

## Identity

| Variable | Default | Description |
|---|---|---|
| `SERVICE_NAME` | `PRODIGY CLASSIC REVIVAL` | Shown in the title bar and on the sign-on screen (up to about 30 characters) |
| `SERVICE_DESCRIPTION` | `An independent tribute to the online services of 1990` | Shown on the sign-on screen |
| `TIMEZONE` | `America/Chicago` | IANA zone for every time shown to members |

## Network

| Variable | Default | Description |
|---|---|---|
| `TELNET_PORT` | `2323` | Port for Telnet. With `compose.yaml` this is the **host** port; the container always uses 2323. |
| `ENABLE_TELNET` | `true` | Turn the Telnet listener off for SSH-only service |
| `TELNET_BIND` | `0.0.0.0` | (compose only) Host address to publish Telnet on, e.g. `127.0.0.1` |
| `SSH_PORT` | `2222` | Port for the SSH terminal (same host/container note) |
| `ENABLE_SSH` | `true` | Turn the SSH listener on or off |
| `SSH_BIND` | `0.0.0.0` | (compose only) Host address to publish SSH on |
| `BIND_HOST` | `0.0.0.0` | Address the process listens on (inside the container) |
| `MAX_CONNECTIONS` | `64` | Simultaneous sessions; extra callers see "All lines are busy" |
| `MAX_CONNECTIONS_PER_IP` | `6` | Simultaneous sessions from one address |
| `SESSION_TIMEOUT` | `900` | Seconds of inactivity before a signed-on member is disconnected |
| `LOGIN_TIMEOUT` | `180` | Seconds allowed at the sign-on screens |

### Browser client (`web` service)

| Variable | Default | Description |
|---|---|---|
| `WEB_PORT` | `8023` | Host port for the browser client (the container always uses 8023) |
| `WEB_BIND` | `127.0.0.1` | (compose only) Host address to publish it on. `0.0.0.0` makes it reachable from your network. |
| `WEB_COOKIE_SECURE` | `false` | Mark the session cookie `Secure`. Set to `true` when the client is served over HTTPS. |
| `WEB_TRUST_PROXY` | `false` | Trust `X-Forwarded-For` and `X-Forwarded-Host` from a reverse proxy. Only enable it with a proxy in front. |
| `WEB_SESSION_HOURS` | `72` | A browser sign-on ends after this many hours |
| `WEB_IDLE_MINUTES` | `120` | ...or after this many minutes without activity |

Guest access, registration, the service name, the information mode and every data provider apply
to the browser exactly as they do to Telnet and SSH.

## Storage

| Variable | Default | Description |
|---|---|---|
| `DATA_DIR` | `/data` in the image | Database, SSH host key. Must be persistent. |
| `LOG_DIR` | `/logs` in compose | Rotating log file (also logged to stdout) |
| `DATABASE_URL` | SQLite in `DATA_DIR` | SQLAlchemy async URL. Only SQLite is tested; leave unset. |

## Accounts

| Variable | Default | Description |
|---|---|---|
| `ADMIN_USERNAME` | `SYSOP01A` | Member ID of the administrator created by `create-sysop` (3-12 letters/digits) |
| `ADMIN_INITIAL_PASSWORD_FILE` | unset | If set, and no sysop exists yet, the sysop is created at start-up with the password in this file (Docker secret). The password must be changed at first sign-on. Delete the file afterwards. |
| `ENABLE_GUEST_ACCESS` | `true` | Allow `GUEST` sign-on (read-only: no mail, posting, shopping or scores) |
| `ENABLE_REGISTRATION` | `true` | Allow `NEW` members to join |
| `LOGIN_MAX_FAILURES` | `5` | Failed passwords before an account is locked |
| `LOGIN_LOCKOUT_MINUTES` | `15` | How long the lock lasts |
| `MAILBOX_LIMIT` | `200` | Messages per inbox before new mail is refused |
| `MAIL_SEND_PER_HOUR` | `30` | Messages a member may send per hour |
| `POSTS_PER_HOUR` | `30` | Board posts a member may make per hour |

Fixed limits (not configurable): 12 failed sign-ons per address per 15 minutes; 3 new
registrations per address per hour; 5 recipients per message.

## Information mode

| Variable | Default | Description |
|---|---|---|
| `DEFAULT_MODE` | `live` | `live` shows current information; `historical` is the 1990 simulation. Members can switch for themselves (JUMP: MODE); the sysop can change the default at run time. |
| `HISTORICAL_YEAR` | `1990` | The year shown in historical mode (the month and day stay current) |

## Data providers

All outbound requests use a descriptive `User-Agent`, time out after `HTTP_TIMEOUT` seconds
(default 12), retry with back-off, and are paced per host. Results are cached in the database, so a
provider outage only means slightly older data, which is shown as **NOT CURRENT**.

### News

| Variable | Default | Description |
|---|---|---|
| `NEWS_REFRESH_INTERVAL` | `1200` | Seconds between feed refreshes (feeds are polled concurrently) |
| `NEWS_RETENTION_DAYS` | `7` | Older stories are deleted |
| `NEWS_FEEDS_FILE` | bundled list | YAML file with the **initial** feeds, e.g. `/config/feeds.yaml`. Read only while the database has no sources; afterwards use *SysOp → News sources*. |

The bundled feeds are public RSS feeds from NPR, the BBC and NASA (see
[`content/feeds.yaml`](src/prodigy_revival/content/feeds.yaml)). The service displays only the
headline, the summary the publisher includes in its own feed, the source name, the time and the
link. It never fetches or displays full articles. Before running a public instance, check that the
feeds you use allow this kind of display, and replace any that don't. Format:

```yaml
feeds:
  - name: Example Local News
    url: https://example.com/rss
    category: local        # national, world, business, technology, science, entertainment, sports, local
```

A source counts as healthy if it answered in the last three refresh intervals; otherwise its desk
shows **NOT CURRENT**. Stories with the same link or the same headline are shown only once.

### Weather

| Variable | Default | Description |
|---|---|---|
| `WEATHER_PROVIDER` | `auto` | `auto`: National Weather Service for US locations, Open-Meteo elsewhere and as the US fallback. `nws` or `open-meteo` to force one. |
| `WEATHER_UNITS` | `imperial` | `imperial` (°F, mph, inches) or `metric` |
| `WEATHER_REFRESH_INTERVAL` | `1200` | Cache lifetime and refresh period, in seconds |
| `DEFAULT_LOCATION` | `53703` | US ZIP code or "City, Country", used for members who haven't chosen one |
| `NWS_USER_AGENT` | `HTTP_USER_AGENT` | The NWS [asks](https://www.weather.gov/documentation/services-web-api) API users to identify themselves with contact information, e.g. `(my-site.example, sysop@my-site.example)` |

- **National Weather Service** (api.weather.gov): free, no key, US only. Data are US government
  works. Observations come from the nearest station; forecasts by 12-hour period; active alerts.
- **Open-Meteo** (api.open-meteo.com): free, no key, worldwide. The free API is for
  **non-commercial** use with fair-use limits; a commercial instance needs their paid plan. Data are
  licensed CC BY 4.0, and the source is shown on every weather screen.
- **Geocoding**: US ZIP codes via [Zippopotam.us](https://www.zippopotam.us/); city names via the
  Open-Meteo geocoding API. Resolved places are cached for 30 days.

### Sports

| Variable | Default | Description |
|---|---|---|
| `SPORTS_PROVIDER` | `thesportsdb` | `thesportsdb` or `none` |
| `THESPORTSDB_API_KEY` | `123` | `123` is TheSportsDB's public free key |
| `SPORTS_LEAGUES` | `NFL,NBA,NHL,MLB,NCAAF,NCAAB` | Choose from `NFL NBA NHL MLB NCAAF NCAAB MLS` |
| `SPORTS_REFRESH_INTERVAL` | `1800` | Seconds between refreshes (the refresh walks the leagues slowly to respect rate limits) |

**Limitations, stated plainly:** there is no free, licensed, complete live-score API for the major
US leagues. With the free key, TheSportsDB returns only a **sample of each day's games** (often 3–5)
and no standings. The scoreboard says so on screen, and a day the provider couldn't deliver is shown
as "not available right now", never as "no games". A
[TheSportsDB Patreon key](https://www.thesportsdb.com/pricing) (a few dollars a month) turns on full
schedules, the v2 livescore feed, and standings. Scores are never invented; if nothing is available,
the screen says so. Sports *headlines* come from the news feeds in the Sports category.

### Finance

| Variable | Default | Description |
|---|---|---|
| `FINANCE_PROVIDER` | `none` | `none`, `finnhub` or `alphavantage` (stock quotes) |
| `FINNHUB_API_KEY` | | Free key from [finnhub.io](https://finnhub.io/register): 60 calls/minute |
| `ALPHAVANTAGE_API_KEY` | | Free key from [alphavantage.co](https://www.alphavantage.co/support/#api-key): 25 calls/day, so keep `FINANCE_SYMBOLS` short |
| `FINANCE_SYMBOLS` | `SPY,DIA,QQQ,AAPL,MSFT,IBM` | Symbols on the market overview. SPY, DIA and QQQ are ETFs that track the S&P 500, Dow and Nasdaq-100; they are labelled as proxies, because free tiers don't include the indices themselves. |
| `FINANCE_REFRESH_INTERVAL` | `1200` | Seconds between refreshes |
| `CURRENCY_BASE` | `USD` | Base currency |
| `CURRENCY_SYMBOLS` | `EUR,GBP,JPY,CAD,CHF,MXN,AUD` | Currencies listed |

Currency rates come from [Frankfurter](https://frankfurter.dev/), which republishes the European
Central Bank's daily reference rates. No key is needed, and the rates are labelled with their
publication date. Stock quotes are always labelled with source and time. Free tiers are typically
delayed or end-of-day, and the screens never call them real-time. Without a key, the markets screens
say that quotes are not configured rather than show anything made up.

## Logging

| Variable | Default | Description |
|---|---|---|
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `LOG_FORMAT` | `json` | `json` (one object per line) or `text` |

Passwords are never logged. Structured log fields named `password`, `pw`, `token`, `api_key`,
`apikey` or `secret` are redacted.

## Advanced

| Variable | Default | Description |
|---|---|---|
| `HTTP_USER_AGENT` | `prodigy-classic-revival/<version> (+repo URL)` | Sent to every provider |
| `HTTP_TIMEOUT` | `12` | Seconds per provider request |
| `INSTANCE_ID` | hostname + pid + random suffix | Identifies this process for scheduler leader election. Several instances sharing one database elect a single leader to run background jobs. |
