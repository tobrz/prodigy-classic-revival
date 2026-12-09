"""Runtime configuration, read from environment variables (and an optional .env file).

Every setting has a safe default so the service starts with no configuration at all.
API credentials are optional: features that need one show a clear "not configured"
notice instead of fabricated data.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Identity -------------------------------------------------------------------------
    service_name: str = "PRODIGY CLASSIC REVIVAL"
    service_description: str = "An independent tribute to the online services of 1990"
    timezone: str = "America/Chicago"

    # --- Network ---------------------------------------------------------------------------
    bind_host: str = "0.0.0.0"  # noqa: S104 - a server must listen on all interfaces in a container
    telnet_port: int = 2323
    enable_telnet: bool = True
    ssh_port: int = 2222
    enable_ssh: bool = True
    max_connections: int = 64
    max_connections_per_ip: int = 6
    session_timeout: int = 900  # seconds of inactivity before disconnect
    login_timeout: int = 180  # seconds allowed to finish logging in

    # --- Storage ---------------------------------------------------------------------------
    data_dir: Path = Path("./data")
    log_dir: Path | None = None
    database_url: str = ""  # default: sqlite in data_dir

    # --- Accounts --------------------------------------------------------------------------
    admin_username: str = "SYSOP01A"
    admin_initial_password_file: Path | None = None
    enable_guest_access: bool = True
    enable_registration: bool = True
    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    mailbox_limit: int = 200
    mail_send_per_hour: int = 30
    posts_per_hour: int = 30

    # --- Information mode ------------------------------------------------------------------
    default_mode: Literal["live", "historical"] = "live"
    historical_year: int = 1990

    # --- Graphical browser client (the `web` container) ----------------------------------
    web_port: int = 8023
    web_cookie_secure: bool = False  # set true when served over HTTPS (reverse proxy)
    web_trust_proxy: bool = False  # honor X-Forwarded-For / X-Forwarded-Host from your proxy
    web_session_hours: int = 72  # absolute lifetime of a browser sign-on
    web_idle_minutes: int = 120  # browser sign-on ends after this much inactivity

    # --- Data providers --------------------------------------------------------------------
    http_user_agent: str = "prodigy-classic-revival/0.1 (+https://github.com/tobrz/prodigy-classic-revival)"
    http_timeout: float = 12.0
    news_refresh_interval: int = 1200
    news_retention_days: int = 7
    news_feeds_file: Path | None = None  # YAML; defaults to the bundled list
    weather_refresh_interval: int = 1200
    weather_provider: Literal["auto", "nws", "open-meteo"] = "auto"
    weather_units: Literal["imperial", "metric"] = "imperial"
    nws_user_agent: str = ""  # NWS asks for contact info; falls back to http_user_agent
    default_location: str = "53703"  # US ZIP code or "City, Country"
    sports_refresh_interval: int = 1800
    sports_provider: Literal["thesportsdb", "none"] = "thesportsdb"
    thesportsdb_api_key: SecretStr = SecretStr("123")  # TheSportsDB's public free key
    sports_leagues: str = "NFL,NBA,NHL,MLB,NCAAF,NCAAB"
    finance_refresh_interval: int = 1200
    finance_provider: Literal["none", "finnhub", "alphavantage"] = "none"
    finnhub_api_key: SecretStr = SecretStr("")
    alphavantage_api_key: SecretStr = SecretStr("")
    finance_symbols: str = "SPY,DIA,QQQ,AAPL,MSFT,IBM"
    currency_base: str = "USD"
    currency_symbols: str = "EUR,GBP,JPY,CAD,CHF,MXN,AUD"

    # --- Operations ------------------------------------------------------------------------
    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"
    instance_id: str = ""  # identifies this process for scheduler leader election

    @field_validator("admin_username")
    @classmethod
    def _upper_admin(cls, v: str) -> str:
        v = v.strip().upper()
        if not (3 <= len(v) <= 12 and v.isalnum()):
            raise ValueError("ADMIN_USERNAME must be 3-12 letters/digits")
        return v

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{(self.data_dir / 'prodigy.db').resolve()}"

    @property
    def sync_db_url(self) -> str:
        """URL for Alembic, which runs migrations synchronously."""
        return self.db_url.replace("+aiosqlite", "").replace("+asyncpg", "+psycopg")

    @property
    def league_list(self) -> list[str]:
        return [x.strip().upper() for x in self.sports_leagues.split(",") if x.strip()]

    @property
    def symbol_list(self) -> list[str]:
        return [x.strip().upper() for x in self.finance_symbols.split(",") if x.strip()]

    @property
    def currency_list(self) -> list[str]:
        return [x.strip().upper() for x in self.currency_symbols.split(",") if x.strip()]

    @property
    def nws_agent(self) -> str:
        return self.nws_user_agent or self.http_user_agent


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
