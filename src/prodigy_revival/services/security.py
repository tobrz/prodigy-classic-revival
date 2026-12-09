"""Password hashing and in-memory rate limiting."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Argon2id with argon2-cffi's RFC 9106 "low memory" profile (t=3, m=64 MiB, p=4).
_hasher = PasswordHasher()
# Hashing is deliberately expensive: run it off the event loop and cap concurrency so a burst
# of login attempts cannot starve interactive sessions or exhaust memory.
_hash_slots = asyncio.Semaphore(2)
_DUMMY_HASH = _hasher.hash("not-a-real-password-used-for-timing")

PASSWORD_MIN = 8
PASSWORD_MAX = 72


def password_problem(pw: str) -> str | None:
    if len(pw) < PASSWORD_MIN:
        return f"Passwords must be at least {PASSWORD_MIN} characters."
    if len(pw) > PASSWORD_MAX:
        return f"Passwords may be at most {PASSWORD_MAX} characters."
    if pw.strip() != pw:
        return "Passwords may not begin or end with a space."
    if len(set(pw)) < 4:
        return "That password is too simple."
    return None


async def hash_password(pw: str) -> str:
    async with _hash_slots:
        return await asyncio.to_thread(_hasher.hash, pw)


async def verify_password(stored_hash: str | None, pw: str) -> bool:
    """Constant-ish time verify; an unknown account still costs one hash."""
    async with _hash_slots:
        return await asyncio.to_thread(_verify, stored_hash or _DUMMY_HASH, pw, stored_hash is None)


def _verify(h: str, pw: str, dummy: bool) -> bool:
    try:
        ok = _hasher.verify(h, pw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return ok and not dummy


def needs_rehash(h: str) -> bool:
    try:
        return _hasher.check_needs_rehash(h)
    except InvalidHashError:
        return True


class RateLimiter:
    """Sliding-window limiter keyed by an arbitrary string (IP address, member ID...)."""

    def __init__(self, limit: int, window: float) -> None:
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if not q:
            self._hits.pop(key, None)
            q = self._hits[key]
        return q

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self._prune(key, now)
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True

    def count(self, key: str) -> int:
        return len(self._prune(key, time.monotonic()))

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)
