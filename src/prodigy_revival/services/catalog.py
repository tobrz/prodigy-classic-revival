"""Built-in content: seeding, advertisements, announcements, shopping, scores, settings."""

from __future__ import annotations

import random
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete, func, select

from ..db import Database
from ..db.models import (
    Ad,
    Announcement,
    AuditLog,
    Board,
    CartItem,
    HighScore,
    Member,
    Order,
    Post,
    Product,
    Setting,
    Topic,
    utcnow,
)

CONTENT = Path(__file__).resolve().parent.parent / "content"


@cache
def load(name: str) -> dict[str, Any]:
    return yaml.safe_load((CONTENT / name).read_text(encoding="utf-8"))


async def seed(db: Database) -> dict[str, int]:
    """Create default boards, ads and catalog on first start. Never overwrites existing data."""
    out = {"boards": 0, "ads": 0, "products": 0}
    async with db.tx() as s:
        if not (await s.execute(select(func.count(Board.id)))).scalar_one():
            data = load("boards.yaml")
            for i, b in enumerate(data["boards"]):
                s.add(Board(slug=b["slug"], name=b["name"], description=b.get("description", ""), sort=i * 10))
                out["boards"] += 1
        if not (await s.execute(select(func.count(Ad.id)))).scalar_one():
            for a in load("ads.yaml")["ads"]:
                s.add(Ad(advertiser=a["advertiser"], headline=a["headline"][:76], tagline=a.get("tagline", "")[:76],
                         body=a.get("body", ""), category=a.get("category", "general")))
                out["ads"] += 1
        if not (await s.execute(select(func.count(Product.id)))).scalar_one():
            for dept, d in load("catalog.yaml")["departments"].items():
                for it in d["items"]:
                    s.add(Product(sku=it["sku"], department=dept, name=it["name"],
                                  price_cents=round(float(it["price"]) * 100), description=it.get("desc", "")))
                    out["products"] += 1
    return out


async def seed_welcome(db: Database, sysop: Member) -> None:
    """Post the welcome topic once a SysOp exists."""
    w = load("boards.yaml").get("welcome")
    if not w:
        return
    async with db.tx() as s:
        b = (await s.execute(select(Board).where(Board.slug == w["board"]))).scalar_one_or_none()
        if b is None or (await s.execute(select(func.count(Topic.id)).where(Topic.board_id == b.id))).scalar_one():
            return
        t = Topic(board_id=b.id, subject=w["subject"], author_pk=sysop.id, post_count=1, pinned=True)
        s.add(t)
        await s.flush()
        s.add(Post(topic_id=t.id, board_id=b.id, number=b.next_number, author_pk=sysop.id, body=w["body"].strip()))
        b.next_number += 1


class SettingsStore:
    DEFAULTS = {"default_mode": "", "guest_access": "", "featured_game": "maze", "motd": "", "disabled_areas": ""}

    def __init__(self, db: Database) -> None:
        self.db = db
        self._cache: dict[str, str] = {}

    async def load(self) -> None:
        async with self.db.session() as s:
            self._cache = {k.key: k.value for k in (await s.execute(select(Setting))).scalars()}

    def get(self, key: str, default: str = "") -> str:
        return self._cache.get(key, self.DEFAULTS.get(key, default)) or default

    async def set(self, key: str, value: str, actor: str = "") -> None:
        async with self.db.tx() as s:
            row = await s.get(Setting, key)
            if row is None:
                s.add(Setting(key=key, value=value))
            else:
                row.value = value
            s.add(AuditLog(actor=actor[:12], action="admin.setting", target=key, detail=value[:300]))
        self._cache[key] = value


class AdService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._ads: list[Ad] = []
        self._loaded_at: datetime | None = None

    async def active(self) -> list[Ad]:
        now = utcnow()
        if self._loaded_at is None or (now - self._loaded_at).total_seconds() > 60:
            async with self.db.session() as s:
                self._ads = list((await s.execute(select(Ad).where(Ad.active.is_(True)).order_by(Ad.id))).scalars())
            self._loaded_at = now
        return self._ads

    def invalidate(self) -> None:
        self._loaded_at = None

    async def pick(self, rng: random.Random, exclude: int | None = None) -> Ad | None:
        ads = [a for a in await self.active() if a.id != exclude] or await self.active()
        if not ads:
            return None
        return rng.choices(ads, weights=[max(1, a.weight) for a in ads])[0]

    async def get(self, ad_id: int) -> Ad | None:
        async with self.db.session() as s:
            return await s.get(Ad, ad_id)

    async def count_view(self, ad_id: int) -> None:
        async with self.db.tx() as s:
            a = await s.get(Ad, ad_id)
            if a:
                a.views += 1

    async def all(self) -> list[Ad]:
        async with self.db.session() as s:
            return list((await s.execute(select(Ad).order_by(Ad.id))).scalars())

    async def save(self, actor: str, ad_id: int | None, **fields) -> Ad:
        async with self.db.tx() as s:
            a = await s.get(Ad, ad_id) if ad_id else None
            if a is None:
                a = Ad(advertiser=fields.get("advertiser", "House"), headline=fields.get("headline", ""))
                s.add(a)
            for k in ("advertiser", "headline", "tagline", "body", "category", "active", "weight"):
                if k in fields:
                    setattr(a, k, fields[k])
            s.add(AuditLog(actor=actor, action="admin.ad_save", target=a.headline[:60]))
            await s.flush()
        self.invalidate()
        return a

    async def delete(self, actor: str, ad_id: int) -> None:
        async with self.db.tx() as s:
            await s.execute(delete(Ad).where(Ad.id == ad_id))
            s.add(AuditLog(actor=actor, action="admin.ad_delete", target=str(ad_id)))
        self.invalidate()


class AnnouncementService:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def current(self, mode: str) -> list[Announcement]:
        now = utcnow()
        async with self.db.session() as s:
            q = (select(Announcement).where(Announcement.active.is_(True), Announcement.mode.in_(["all", mode]))
                 .where((Announcement.starts_at.is_(None)) | (Announcement.starts_at <= now))
                 .where((Announcement.ends_at.is_(None)) | (Announcement.ends_at > now))
                 .order_by(Announcement.created_at.desc()))
            items = list((await s.execute(q)).scalars())
        if mode == "historical":
            for i, a in enumerate(load("historical.yaml").get("fictional_announcements", [])):
                items.append(Announcement(id=-(i + 1), title=a["title"], body=a["body"], fictional=True, mode="historical"))
        return items

    async def all(self) -> list[Announcement]:
        async with self.db.session() as s:
            return list((await s.execute(select(Announcement).order_by(Announcement.created_at.desc()))).scalars())

    async def save(self, actor: str, ann_id: int | None, **fields) -> Announcement:
        async with self.db.tx() as s:
            a = await s.get(Announcement, ann_id) if ann_id else None
            if a is None:
                a = Announcement(title=fields.get("title", ""))
                s.add(a)
            for k in ("title", "body", "mode", "active", "starts_at", "ends_at"):
                if k in fields:
                    setattr(a, k, fields[k])
            s.add(AuditLog(actor=actor, action="admin.announcement_save", target=a.title[:60]))
            await s.flush()
            return a

    async def delete(self, actor: str, ann_id: int) -> None:
        async with self.db.tx() as s:
            await s.execute(delete(Announcement).where(Announcement.id == ann_id))
            s.add(AuditLog(actor=actor, action="admin.announcement_delete", target=str(ann_id)))


class ShopService:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def departments() -> list[tuple[str, str]]:
        return [(k, v["title"]) for k, v in load("catalog.yaml")["departments"].items()]

    async def products(self, dept: str) -> list[Product]:
        async with self.db.session() as s:
            q = select(Product).where(Product.department == dept, Product.active.is_(True)).order_by(Product.sku)
            return list((await s.execute(q)).scalars())

    async def cart(self, pk: int) -> list[CartItem]:
        async with self.db.session() as s:
            return list((await s.execute(select(CartItem).where(CartItem.member_pk == pk))).unique().scalars())

    async def add(self, pk: int, product_id: int, qty: int = 1) -> None:
        async with self.db.tx() as s:
            it = await s.get(CartItem, (pk, product_id))
            if it is None:
                s.add(CartItem(member_pk=pk, product_id=product_id, qty=max(1, min(qty, 99))))
            else:
                it.qty = max(1, min(it.qty + qty, 99))

    async def remove(self, pk: int, product_id: int) -> None:
        async with self.db.tx() as s:
            await s.execute(delete(CartItem).where(CartItem.member_pk == pk, CartItem.product_id == product_id))

    async def checkout(self, pk: int, ship_method: str) -> Order | None:
        """Creates a SIMULATED order. No payment is taken and nothing ships."""
        async with self.db.tx() as s:
            items = list((await s.execute(select(CartItem).where(CartItem.member_pk == pk))).unique().scalars())
            if not items:
                return None
            lines = [{"sku": i.product.sku, "name": i.product.name, "qty": i.qty, "price_cents": i.product.price_cents}
                     for i in items]
            subtotal = sum(x["qty"] * x["price_cents"] for x in lines)
            ship = {"standard": 495, "express": 1295}.get(ship_method, 495)
            o = Order(member_pk=pk, total_cents=subtotal + ship, items=lines, ship_method=ship_method)
            s.add(o)
            await s.execute(delete(CartItem).where(CartItem.member_pk == pk))
            await s.flush()
            return o

    async def orders(self, pk: int) -> list[Order]:
        async with self.db.session() as s:
            q = select(Order).where(Order.member_pk == pk).order_by(Order.created_at.desc()).limit(20)
            return list((await s.execute(q)).scalars())


class ScoreService:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def record(self, game: str, member: Member, score: int, detail: str = "", day: str = "") -> None:
        if member.member_id == "GUEST":
            return
        async with self.db.tx() as s:
            s.add(HighScore(game=game, member_pk=member.id, score=score, detail=detail[:60], day=day))

    async def top(self, game: str, limit: int = 10, day: str = "", lower_is_better: bool = False) -> list[HighScore]:
        async with self.db.session() as s:
            q = select(HighScore).where(HighScore.game == game)
            if day:
                q = q.where(HighScore.day == day)
            q = q.order_by(HighScore.score.asc() if lower_is_better else HighScore.score.desc(),
                           HighScore.created_at).limit(limit)
            return list((await s.execute(q)).unique().scalars())

    async def played_today(self, game: str, member_pk: int, day: str) -> bool:
        async with self.db.session() as s:
            q = select(func.count(HighScore.id)).where(HighScore.game == game, HighScore.member_pk == member_pk,
                                                       HighScore.day == day)
            return bool((await s.execute(q)).scalar_one())
