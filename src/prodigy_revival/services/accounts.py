"""Membership: registration, authentication, lockout and administration."""

from __future__ import annotations

import re
import secrets
import string
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select

from ..db import Database
from ..db.models import AuditLog, LoginEvent, Member, utcnow
from .security import hash_password, needs_rehash, password_problem, verify_password

# Members receive identifiers in the commonly remembered Prodigy shape: four letters, two
# digits and a letter (e.g. "WKXB42A"). See HISTORICAL_ACCURACY.md for sourcing notes.
MEMBER_ID_RE = re.compile(r"^[A-Z]{4}[0-9]{2}[A-Z]$")
ANY_ID_RE = re.compile(r"^[A-Z0-9]{3,12}$")
_LETTERS = "".join(c for c in string.ascii_uppercase if c not in "IOQ")
DISPLAY_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .'\-]{1,29}$")
GUEST_ID = "GUEST"


def new_member_id(display_name: str = "") -> str:
    """Four letters (seeded from the name where possible), two digits, one letter."""
    seed = [c for c in display_name.upper() if c in _LETTERS][:2]
    letters = seed + [secrets.choice(_LETTERS) for _ in range(4 - len(seed))]
    digits = f"{secrets.randbelow(100):02d}"
    return "".join(letters) + digits + secrets.choice("ABCDEFGH")


def normalize_id(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", raw or "").upper()[:12]


def display_name_problem(name: str) -> str | None:
    if not DISPLAY_NAME_RE.match(name or ""):
        return "Names are 2-30 characters: letters, digits, spaces, . ' -"
    return None


@dataclass
class AuthResult:
    member: Member | None
    message: str


class Accounts:
    def __init__(self, db: Database, *, max_failures: int = 5, lockout_minutes: int = 15) -> None:
        self.db = db
        self.max_failures = max_failures
        self.lockout = timedelta(minutes=lockout_minutes)

    async def get(self, member_id: str) -> Member | None:
        async with self.db.session() as s:
            return (await s.execute(select(Member).where(Member.member_id == normalize_id(member_id)))).scalar_one_or_none()

    async def get_pk(self, pk: int) -> Member | None:
        async with self.db.session() as s:
            return await s.get(Member, pk)

    async def count(self) -> int:
        async with self.db.session() as s:
            return int((await s.execute(select(func.count(Member.id)))).scalar_one())

    async def register(self, display_name: str, password: str, *, role: str = "member",
                       member_id: str | None = None, location_query: str = "") -> Member:
        if (p := display_name_problem(display_name)) is not None:
            raise ValueError(p)
        if (p := password_problem(password)) is not None:
            raise ValueError(p)
        pw_hash = await hash_password(password)
        async with self.db.tx() as s:
            mid = normalize_id(member_id) if member_id else None
            for _ in range(50):
                candidate = mid or new_member_id(display_name)
                exists = (await s.execute(select(Member.id).where(Member.member_id == candidate))).first()
                if not exists:
                    break
                if mid:
                    raise ValueError("That member ID is already taken.")
            else:  # pragma: no cover - astronomically unlikely
                raise RuntimeError("could not allocate a member ID")
            m = Member(member_id=candidate, display_name=display_name.strip(), password_hash=pw_hash,
                       role=role, location_query=location_query)
            s.add(m)
            s.add(AuditLog(actor=candidate, action="member.register", target=candidate, detail=f"role={role}"))
        return m

    async def authenticate(self, member_id: str, password: str, *, ip: str = "", protocol: str = "") -> AuthResult:
        mid = normalize_id(member_id)
        async with self.db.tx() as s:
            m = (await s.execute(select(Member).where(Member.member_id == mid))).scalar_one_or_none()
            now = utcnow()
            if m is not None and m.locked_until and m.locked_until > now:
                await verify_password(None, password)  # same cost as a real attempt
                s.add(LoginEvent(member_pk=m.id, attempted_id=mid, ip=ip, protocol=protocol, detail="locked"))
                mins = max(1, int((m.locked_until - now).total_seconds() // 60) + 1)
                return AuthResult(None, f"This ID is temporarily locked. Try again in {mins} minute(s).")
            ok = await verify_password(m.password_hash if m else None, password)
            if not ok or m is None:
                if m is not None:
                    m.failed_logins += 1
                    if m.failed_logins >= self.max_failures:
                        m.locked_until = now + self.lockout
                        m.failed_logins = 0
                        s.add(AuditLog(actor="system", action="member.lockout", target=mid, ip=ip))
                s.add(LoginEvent(member_pk=m.id if m else None, attempted_id=mid[:20], ip=ip,
                                 protocol=protocol, detail="bad credentials"))
                return AuthResult(None, "The ID or password you entered is not correct.")
            if m.status != "active":
                s.add(LoginEvent(member_pk=m.id, attempted_id=mid, ip=ip, protocol=protocol, detail=m.status))
                return AuthResult(None, "This membership is suspended. Contact the system operator.")
            m.failed_logins = 0
            m.locked_until = None
            m.session_count += 1
            m.last_login_at = now
            if needs_rehash(m.password_hash):
                m.password_hash = await hash_password(password)
            s.add(LoginEvent(member_pk=m.id, attempted_id=mid, ip=ip, protocol=protocol, success=True))
        return AuthResult(m, "OK")

    async def change_password(self, pk: int, old: str | None, new: str) -> str | None:
        """Returns an error message, or None on success. ``old`` None = admin/forced reset."""
        if (p := password_problem(new)) is not None:
            return p
        async with self.db.tx() as s:
            m = await s.get(Member, pk)
            if m is None:
                return "No such member."
            if old is not None and not await verify_password(m.password_hash, old):
                return "Your current password was not entered correctly."
            m.password_hash = await hash_password(new)
            m.must_change_password = False
            s.add(AuditLog(actor=m.member_id, action="member.password_change", target=m.member_id))
        return None

    async def admin_reset_password(self, actor: str, member_id: str) -> str:
        """Set a random temporary password the member must change at next sign-on."""
        temp = "-".join(secrets.token_hex(2).upper() for _ in range(3))
        async with self.db.tx() as s:
            m = (await s.execute(select(Member).where(Member.member_id == normalize_id(member_id)))).scalar_one_or_none()
            if m is None:
                raise ValueError("No such member.")
            m.password_hash = await hash_password(temp)
            m.must_change_password = True
            m.failed_logins = 0
            m.locked_until = None
            s.add(AuditLog(actor=actor, action="admin.password_reset", target=m.member_id))
        return temp

    async def update(self, pk: int, actor: str = "", **fields) -> Member | None:
        allowed = {"display_name", "role", "status", "location_query", "location_name", "location_lat",
                   "location_lon", "location_country", "term_charset", "term_mode", "term_color", "info_mode",
                   "path_words", "watchlist", "saved_locations", "profile", "blackjack_chips", "locked_until",
                   "must_change_password"}
        async with self.db.tx() as s:
            m = await s.get(Member, pk)
            if m is None:
                return None
            for k, v in fields.items():
                if k not in allowed:
                    raise ValueError(f"field {k} not editable")
                setattr(m, k, v)
            if actor and ({"role", "status"} & fields.keys()):
                s.add(AuditLog(actor=actor, action="admin.member_update", target=m.member_id,
                               detail=", ".join(f"{k}={fields[k]}" for k in fields if k in ("role", "status"))))
        return m

    async def search(self, text: str = "", limit: int = 200) -> list[Member]:
        async with self.db.session() as s:
            q = select(Member).order_by(Member.member_id).limit(limit)
            if text:
                like = f"%{text}%"
                q = q.where((Member.member_id.ilike(like)) | (Member.display_name.ilike(like)))
            return list((await s.execute(q)).scalars())

    async def login_history(self, pk: int, limit: int = 15) -> list[LoginEvent]:
        async with self.db.session() as s:
            q = select(LoginEvent).where(LoginEvent.member_pk == pk).order_by(LoginEvent.at.desc()).limit(limit)
            return list((await s.execute(q)).scalars())


async def audit(db: Database, actor: str, action: str, target: str = "", detail: str = "", ip: str = "") -> None:
    async with db.tx() as s:
        s.add(AuditLog(actor=actor[:12], action=action[:40], target=target[:60], detail=detail[:300], ip=ip[:64]))
