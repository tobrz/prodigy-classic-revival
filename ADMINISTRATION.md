# Administration

## Roles

| Role | Can |
|---|---|
| `member` | Everything a subscriber does: mail, boards, games, shopping, settings |
| `moderator` | Plus: delete and restore posts, pin, close and delete topics on every board |
| `sysop` | Plus: the SysOp area (JUMP: SYSOP) and every administrative function |
| guest | Read-only browsing, if `ENABLE_GUEST_ACCESS=true`. Guests cannot send mail, post, shop or record scores. |

Role and status changes, password resets, moderation actions and lockouts are written to the
**audit log**.

## The first administrator

There are no default credentials. Choose one of:

```sh
docker compose exec app prodigy-revival create-sysop                # prompts for the password
docker compose exec app prodigy-revival create-sysop --name "Pat Smith"
```

or set `ADMIN_INITIAL_PASSWORD_FILE` to a Docker secret (see `compose.example.yaml`). Then the
account is created on first start and must change its password at first sign-on. The member ID
is `ADMIN_USERNAME` (default `SYSOP01A`).

To promote an existing member instead:

```sh
docker compose exec app prodigy-revival set-role ABCD12A sysop
```

## Command-line tools

Run these inside the container: `docker compose exec app prodigy-revival <command>`.

| Command | Purpose |
|---|---|
| `create-sysop [--name NAME] [--password-file FILE]` | Create the administrator account |
| `reset-password MEMBERID` | Print a one-time temporary password; the member must change it at sign-on |
| `set-role MEMBERID member\|moderator\|sysop` | Change a role |
| `list-members` | Member ID, role, status, name |
| `backup [DIR]` | Consistent online snapshot of the database and SSH host key (default `/backups`) |
| `migrate` | Apply database migrations (also done automatically at start-up) |
| `healthcheck` | Exit 0 if the service answers on its port (used by Docker) |

## The SysOp area (JUMP: SYSOP)

| Menu | What you can do |
|---|---|
| **Members** | Search by ID or name. For each member: reset the password (temporary password shown once), suspend or reactivate, make member/moderator/sysop, clear a lockout, see sign-on history, disconnect now. |
| **Bulletin boards** | Add boards; edit a board's name, description, sort order and visibility (hidden boards disappear for members). Moderation itself happens inside each topic (D delete/restore a note, K pin, C close/open, Z delete topic). |
| **News sources** | List feeds with health (last success, failures, last error). Add (name, URL, category), turn on/off, delete, refresh one now. |
| **Data providers & refresh** | Each background job: interval, last success, failures, and whether it is running. Pick one to run it now. Also a read-only view of provider configuration; keys are changed only in `.env`, never on screen. |
| **Announcements** | Publish service announcements (shown on Highlights and under JUMP: ANNOUNCEMENTS) for all, live or historical mode, optionally expiring after N days; edit, turn on/off, delete. |
| **Advertisements** | Create, edit, turn on/off and delete ads: advertiser, headline, tagline, rotation weight, and the page members see when they press LOOK. View counts are aggregate only. |
| **Active sessions** | Who is connected, from where, by Telnet or SSH, idle time, current screen. Pick one to disconnect it. |
| **Audit log** | The latest administrative and security events |
| **Service settings** | Default information mode (live/historical), guest access on/off, featured game, message of the day. These take effect immediately and are stored in the database. |

### SysOp functions in the browser

Sysops signed on in the browser can **JUMP: SYSOP** for member management (search, reset
password, suspend/reactivate, unlock, role), publishing announcements, provider and feed health,
and the audit log. Board setup, news sources, ads, active sessions, refresh jobs and service
settings are in the terminal SysOp area. Every action in either place goes to the same audit log.

## Moderation

Moderators and sysops see extra keys when reading a topic:

- **D**: delete or restore the selected note (the text is hidden from members, and the number is
  kept so the conversation stays readable)
- **K**: pin or unpin the topic (pinned topics stay at the top)
- **C**: close or reopen the topic for replies
- **Z**: delete the whole topic

All of these are logged in the audit log.

To stop a member posting, **suspend** them (Members → member → Suspend). That also signs them off.

## Mode: live and historical

*Live* (default) shows today's date and current information. *Historical* changes the year to
`HISTORICAL_YEAR` and shows retrospectives (clearly labelled summaries, written for this project, of
real events of that year), fictional period announcements and period ads. Each member can switch for
themselves with JUMP: MODE, and the default is set in *Service settings*.

## Backup and restore

All persistent state lives in `DATA_DIR` (`/data` in the container): `prodigy.db` (SQLite, WAL mode)
and `ssh_host_ed25519_key`.

### Back up (online, no downtime)

```sh
docker compose exec app prodigy-revival backup
# -> /backups/prodigy-YYYYMMDD-HHMMSS.db and the SSH host key
docker compose cp app:/backups ./backups-$(date +%F)     # copy off the host
```

`backup` uses SQLite's online backup API, so the snapshot is consistent even while members are
signed on. Do not copy `prodigy.db` alone with `cp` while the service is running: the WAL file
holds recent changes. To schedule backups, add a cron job on the host:

```cron
15 3 * * * cd /opt/prodigy-classic-revival && docker compose exec -T app prodigy-revival backup >/dev/null
```

Old snapshots are not deleted automatically; prune `/backups` as you see fit.

### Restore

```sh
docker compose stop app
# copy the snapshot into the data volume as prodigy.db, removing stale WAL files
docker compose run --rm --no-deps -v "$PWD/backups-2026-12-09:/restore:ro" --entrypoint sh app -c \
  'cp /restore/prodigy-20261209-031500.db /data/prodigy.db && rm -f /data/prodigy.db-wal /data/prodigy.db-shm \
   && cp /restore/ssh_host_ed25519_key /data/ && chmod 600 /data/ssh_host_ed25519_key'
docker compose up -d
docker compose logs --tail 10 app        # "database migrated" ... "service ready"
```

If the snapshot came from an older version, its schema is migrated automatically at start-up.

### Moving to a new server

Back up on the old server, install on the new one (don't run `create-sysop`), restore, and start.
Keeping `ssh_host_ed25519_key` means SSH users won't get a "host key changed" warning.

## Containers

| Service | Runs | Health check |
|---|---|---|
| `app` | Telnet, SSH, background data jobs, migrations | `prodigy-revival healthcheck` |
| `web` | Browser client (HTTP on 8023) | `prodigy-revival healthcheck --web` |

Both use the same data volume. Restarting `web` never disconnects Telnet or SSH members:

```sh
docker compose restart web
docker compose logs --tail 50 web
```

## Logs

- `docker compose logs app`: JSON lines on stdout (or text with `LOG_FORMAT=text`)
- `/logs/prodigy-revival.log` in the container (`prodigy-logs` volume), JSON, rotated at 10 MB × 5 files
- Security-relevant events (sign-on failures, lockouts, role changes, resets, moderation,
  disconnects) are also in the database audit log (SysOp → Audit log)

## Monitoring

- `docker compose ps` shows the health check (TCP connect and a greeting on the Telnet port, or on
  the SSH port if Telnet is disabled).
- *SysOp → Data providers* shows each job's last success and consecutive failures; *News sources*
  shows per-feed errors.
- *JUMP: STATS* shows member, message and post counts, and uptime.
