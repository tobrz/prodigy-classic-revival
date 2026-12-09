# Security

Prodigy Classic Revival is meant to run on the Internet, so treat it like any other public service.
This document describes how it protects members, what it does **not** protect against, and how to
report a vulnerability.

## Telnet is not secure

**Telnet sends everything, including member IDs and passwords, in clear text.** Anyone on the
network path can read it. The project offers Telnet because vintage machines and retro terminal
programs need it, not because it is safe.

- Offer **SSH (port 2222)** and recommend it to members. SSH encrypts the whole session, and the
  service's own sign-on runs inside the encrypted channel.
- Tell members not to reuse a password from anywhere else.
- If Telnet only needs to serve a LAN or VPN, publish it on that interface only
  (`TELNET_BIND=127.0.0.1` or a firewall rule), or turn it off with `ENABLE_TELNET=false`.

The SSH host key is created at first start in `DATA_DIR` (its fingerprint is logged). Keep it with
your backups so returning members don't see a "host key changed" warning.

## What the service does

| Control | Implementation |
|---|---|
| Password storage | Argon2id (argon2-cffi defaults), with automatic rehash when parameters change. Plain-text passwords are never stored or logged. |
| Password policy | 8–72 characters, not trivially repetitive, no leading or trailing spaces |
| No default credentials | The administrator is created explicitly (`create-sysop`) or from a one-time secret file that must be changed at first sign-on |
| Brute-force protection | Account lockout after `LOGIN_MAX_FAILURES` (default 5) for `LOGIN_LOCKOUT_MINUTES`; at most 12 failed sign-ons per address per 15 minutes; failed and unknown IDs get the same answer and similar timing (no account enumeration) |
| Registration abuse | 3 new accounts per address per hour; registration can be turned off |
| Connection limits | `MAX_CONNECTIONS` overall, `MAX_CONNECTIONS_PER_IP` per address; login and idle timeouts |
| Input handling | Every line of member input is length-limited; control characters and terminal escape sequences are removed from anything one member can show another (mail, posts, names, profiles), so members cannot inject ANSI codes into other members' screens |
| Database | SQLAlchemy ORM with bound parameters throughout; no SQL built from user input |
| Authorization | Roles (member, moderator, sysop) are checked on the server side for every privileged action, not just hidden in menus; mail is retrievable only by its owner |
| Anti-spam | Per-member mail and post rate limits; mailbox size limit; 5 recipients per message |
| Audit | Sign-ons (success and failure), lockouts, password resets, role and status changes, moderation and disconnects are recorded in the audit log |
| Secrets | API keys come only from the environment, are held as secret values, are sent in headers where the provider allows, are redacted from logs and are never shown on screen |
| Container | Non-root user (uid 10001), read-only root filesystem, all Linux capabilities dropped, `no-new-privileges`, memory and CPU limits, minimal Debian slim base with packages upgraded at build time |
| Network | No administrative network interface at all; administration happens in the terminal UI (sysop role) or through `docker compose exec` |
| Outbound requests | Only to the configured providers; time-outs, response size caps, bounded concurrency and per-host pacing |
| Supply chain | Dependencies pinned with hashes (`requirements.lock`); CI runs `pip-audit`, Ruff security rules (Bandit) and a Trivy scan of the image |

## The browser client

| Control | Implementation |
|---|---|
| Sessions | A random 256-bit token in an `HttpOnly`, `SameSite=Strict` cookie (`Secure` with `WEB_COOKIE_SECURE=true`). The database stores only its SHA-256 hash. A new token is issued at every sign-on, so sessions can't be fixed in advance. Idle and absolute expiry are enforced on the server. |
| CSRF | Every state-changing request needs the session's CSRF token in a header. Before sign-on it needs a custom header, which forces a CORS preflight that the server never approves. A foreign `Origin` is refused. |
| XSS | The client builds every screen from DOM text nodes (`textContent`). No HTML from the server or from members is ever parsed. The Content-Security-Policy allows scripts, styles and images only from the service itself: no inline script, no `eval`, no framing (`frame-ancestors 'none'`). |
| Other headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a restrictive `Permissions-Policy`, `Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy`, and `Cache-Control: no-store` on API responses |
| Same rules as the terminal | Sign-on uses the same Argon2id check, lockout, per-address throttling, registration limits, roles and audit log as Telnet and SSH. Browser sign-ons appear in members' login history as `web`. |
| Limits | 64 KB request bodies; all text fields length-limited by the same services the terminal uses |
| Exposure | Published on `127.0.0.1` by default. Serve it to the Internet only through an HTTPS reverse proxy ([INSTALL.md](INSTALL.md#6-the-browser-client-https-and-reverse-proxies)). |
| Tracking | No third-party scripts, fonts, analytics or cookies other than the session cookie |

## What it does not do

- It does not encrypt Telnet (see above), and it does not serve HTTPS by itself. Use a reverse proxy.
- It does not verify email addresses or real identities. Member IDs are pseudonymous.
- Private mail is stored unencrypted in the database. The sysop (anyone with access to the host)
  can read it. Tell your members.
- It has no CAPTCHA. If registration abuse becomes a problem, turn registration off and create
  accounts yourself.
- Rate limiters are in memory, per process, and reset at restart. Lockouts are stored in the
  database and survive restarts.

## Hardening checklist for a public instance

1. Build from a tagged release and keep it updated (`git pull && docker compose up -d --build`).
2. Create the sysop with a long, unique password; don't share the sysop account.
3. Prefer SSH; restrict or disable Telnet if you can.
4. Put the host behind a firewall that allows only 2222 (and 2323 if you choose).
5. Set `NWS_USER_AGENT` to contact details for your instance (the NWS asks for this).
6. Schedule `prodigy-revival backup` and copy backups off the host.
7. Watch the logs and the audit log for repeated lockouts.
8. Review the news feeds and provider terms for your use (see CONFIGURATION.md).
9. Run a security test of your own deployment before you announce it publicly.

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's private
[vulnerability reporting](https://github.com/tobrz/prodigy-classic-revival/security/advisories/new)
for this repository. Include steps to reproduce and the version (`prodigy-revival --version`).
Expect an acknowledgement within a week. Fixes are released as a new patch version with a note in
the CHANGELOG.

## Supported versions

Only the latest release receives security fixes.
