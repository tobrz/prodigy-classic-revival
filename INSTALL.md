# Installing Prodigy Classic Revival

## Requirements

- Linux (amd64 or arm64), macOS or Windows with **Docker Engine 24+** and the **Compose plugin**.
- About 100 MB of RAM and a fraction of a CPU core for a small community. The measured figures are
  under [Resource usage](#resource-usage).
- Outbound HTTPS to the data providers, if you want live information.
- Inbound TCP 2323 (Telnet) and/or 2222 (SSH).

## 1. Quick install with Docker Compose

```sh
git clone https://github.com/tobrz/prodigy-classic-revival.git
cd prodigy-classic-revival
cp .env.example .env          # optional, but recommended: set SERVICE_NAME, TIMEZONE, DEFAULT_LOCATION
docker compose up -d --build  # builds the image from source, then starts it
docker compose ps             # wait for "(healthy)"
```

Create the administrator (sysop) account. The service never ships with a default password:

```sh
docker compose exec app prodigy-revival create-sysop
```

You are asked for a password twice; the member ID is `ADMIN_USERNAME` (default `SYSOP01A`).
Then connect:

```sh
telnet localhost 2323
ssh -p 2222 me@localhost        # encrypted; sign on at the service's own prompt
```

### Pinning a version

Check out a release tag before building: `git checkout v0.1.0 && docker compose up -d --build`.

Prebuilt images on GHCR are not published at this time; always build from source as above.

## 2. Alternative: bind mounts and an automatic sysop

`compose.example.yaml` keeps data in `./data`, `./logs` and `./backups` beside the compose file, and
creates the sysop on first start from a Docker secret:

```sh
mkdir -p data logs backups config secrets
sudo chown -R 10001:10001 data logs backups          # the container runs as uid/gid 10001
openssl rand -base64 18 > secrets/admin_password && chmod 600 secrets/admin_password
docker compose -f compose.example.yaml up -d --build
cat secrets/admin_password                            # sign on as SYSOP01A with this
rm secrets/admin_password                             # after your first sign-on
```

The service makes you change that password the first time you sign on.

## 3. Upgrading

```sh
docker compose exec app prodigy-revival backup        # always back up first
git pull
docker compose up -d --build
docker compose logs --tail 20 app                     # "database migrated" ... "service ready"
```

Database migrations run automatically when the service starts. Member accounts, mail, boards,
scores and settings live in the data volume, which upgrades never touch. Built-in content (boards,
ads, catalog) is seeded only into an empty database, so your edits are never overwritten.

## 4. Running without Docker

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/) (or pip).

```sh
uv sync --no-dev
cp .env.example .env
uv run prodigy-revival create-sysop
uv run prodigy-revival serve
```

A systemd unit for this setup:

```ini
[Unit]
Description=Prodigy Classic Revival
After=network-online.target

[Service]
User=prodigy
WorkingDirectory=/opt/prodigy-classic-revival
ExecStart=/opt/prodigy-classic-revival/.venv/bin/prodigy-revival serve
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/opt/prodigy-classic-revival/data

[Install]
WantedBy=multi-user.target
```

## 5. Ports and firewalls

| Port | Protocol | Expose publicly? |
|---|---|---|
| 2323 | Telnet (plain text) | Only if you accept unencrypted logins. Restrict it with `TELNET_BIND=127.0.0.1` or a firewall otherwise. |
| 2222 | SSH | Yes; this is the recommended public entry point |

To serve on the classic port 23, publish it on the host (for example `TELNET_PORT=23`). The
container itself always listens on 2323 as a non-root user.

## Resource usage

Measured on a 4 vCPU x86-64 VM (Docker 29, image 344 MB uncompressed):

| Situation | Memory | CPU |
|---|---|---|
| Idle after start-up and the first data refresh | 76 MiB | < 1 % |
| 25 simultaneous Telnet sessions browsing news, weather, boards, sports and games | 86 MiB | < 5 % in bursts |

The default compose limits (1 CPU, 512 MB) leave plenty of headroom. A 1 vCPU / 1 GB VM is enough
for a small community.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `docker compose ps` never shows healthy | `docker compose logs app`. Usually the port is already in use on the host; change `TELNET_PORT`. |
| Log says `no sysop account yet` | Run `docker compose exec app prodigy-revival create-sysop`. |
| Boxes look like `Ä³Ú` or `â”€` | Change the character set: *Member Services → Terminal settings* (UTF-8, CP437 or ASCII). |
| Colors are garbled or escape codes show up | Choose *plain* mode in Terminal settings, or use a client with ANSI support. |
| Screen too tall or short | The service uses 25 rows if your terminal reports at least 25, otherwise 24. Set your client to 80×25. |
| Backspace doesn't work | Most clients send DEL or BS and both work; in PuTTY set *Terminal → Keyboard → Backspace* to Control-H or Control-? |
| Weather says "temporarily unavailable" | The provider could not be reached; the last good report is shown once one exists. Check outbound HTTPS. |
| Sports shows only a few games | That is TheSportsDB's free tier; see [CONFIGURATION.md](CONFIGURATION.md#sports). |
| `Too many connections from your address` | Raise `MAX_CONNECTIONS_PER_IP` (for example when many people share one NAT). |
| Locked out after failed sign-ons | Wait `LOGIN_LOCKOUT_MINUTES`, or a sysop can unlock the account. |
