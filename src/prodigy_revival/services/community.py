"""Message Center (member-to-member mail) and bulletin boards."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, func, select, update

from ..db import Database
from ..db.models import AuditLog, Board, BoardRead, Mail, Member, Post, Topic, utcnow
from .accounts import normalize_id
from .security import RateLimiter

MAX_SUBJECT = 60
MAX_BODY = 8000
MAX_RECIPIENTS = 5


class CommunityError(ValueError):
    pass


def clean_text(s: str, limit: int) -> str:
    """Strip control characters (incl. escape sequences) so members cannot inject terminal codes."""
    s = "".join(ch for ch in s if ch == "\n" or (ord(ch) >= 32 and ord(ch) != 127 and not 0x80 <= ord(ch) < 0xA0))
    return s.strip()[:limit]


class MailService:
    def __init__(self, db: Database, *, mailbox_limit: int = 200, per_hour: int = 30) -> None:
        self.db = db
        self.mailbox_limit = mailbox_limit
        self.limiter = RateLimiter(per_hour, 3600)

    async def unread_count(self, pk: int) -> int:
        async with self.db.session() as s:
            q = select(func.count(Mail.id)).where(Mail.owner_pk == pk, Mail.folder == "inbox", Mail.is_read.is_(False))
            return int((await s.execute(q)).scalar_one())

    async def folder(self, pk: int, folder: str, search: str = "", limit: int = 500) -> list[Mail]:
        async with self.db.session() as s:
            q = select(Mail).where(Mail.owner_pk == pk, Mail.folder == folder)
            if search:
                like = f"%{search}%"
                q = q.where(Mail.subject.ilike(like) | Mail.body.ilike(like) | Mail.to_ids.ilike(like))
            q = q.order_by(Mail.created_at.desc(), Mail.id.desc()).limit(limit)
            return list((await s.execute(q)).unique().scalars())

    async def get(self, pk: int, mail_id: int, mark_read: bool = True) -> Mail | None:
        async with self.db.tx() as s:
            m = await s.get(Mail, mail_id)
            if m is None or m.owner_pk != pk:  # members can only ever open their own copies
                return None
            if mark_read and not m.is_read:
                m.is_read = True
            return m

    async def resolve(self, ids_text: str) -> tuple[list[Member], list[str]]:
        raw = [normalize_id(x) for x in ids_text.replace(",", " ").split() if x.strip()]
        seen: list[str] = []
        for r in raw:
            if r and r not in seen:
                seen.append(r)
        if len(seen) > MAX_RECIPIENTS:
            raise CommunityError(f"At most {MAX_RECIPIENTS} recipients per message.")
        async with self.db.session() as s:
            found = list((await s.execute(select(Member).where(Member.member_id.in_(seen)))).scalars())
        names = {m.member_id for m in found}
        return found, [x for x in seen if x not in names]

    async def send(self, sender: Member, to_text: str, subject: str, body: str, draft_id: int | None = None) -> list[str]:
        subject = clean_text(subject, MAX_SUBJECT) or "(no subject)"
        body = clean_text(body, MAX_BODY)
        if not body:
            raise CommunityError("The message is empty.")
        recipients, missing = await self.resolve(to_text)
        if missing:
            raise CommunityError("Unknown member ID: " + ", ".join(missing))
        if not recipients:
            raise CommunityError("Enter at least one member ID.")
        if not self.limiter.allow(sender.member_id):
            raise CommunityError("You have sent too many messages recently. Please wait a while.")
        delivered: list[str] = []
        async with self.db.tx() as s:
            for r in recipients:
                if r.status != "active":
                    continue
                n = (await s.execute(select(func.count(Mail.id)).where(Mail.owner_pk == r.id))).scalar_one()
                if n >= self.mailbox_limit:
                    raise CommunityError(f"{r.member_id}'s mailbox is full.")
                s.add(Mail(owner_pk=r.id, folder="inbox", from_pk=sender.id, to_ids=" ".join(x.member_id for x in recipients),
                           subject=subject, body=body))
                delivered.append(r.member_id)
            s.add(Mail(owner_pk=sender.id, folder="sent", from_pk=sender.id, is_read=True,
                       to_ids=" ".join(x.member_id for x in recipients), subject=subject, body=body))
            if draft_id:
                await s.execute(delete(Mail).where(Mail.id == draft_id, Mail.owner_pk == sender.id, Mail.folder == "drafts"))
            # keep the sender's own mailbox within bounds by trimming the oldest sent copies
            sent_ids = (await s.execute(select(Mail.id).where(Mail.owner_pk == sender.id, Mail.folder == "sent")
                                        .order_by(Mail.created_at.desc()).offset(self.mailbox_limit))).scalars().all()
            if sent_ids:
                await s.execute(delete(Mail).where(Mail.id.in_(sent_ids)))
        return delivered

    async def save_draft(self, owner: Member, to_text: str, subject: str, body: str, draft_id: int | None = None) -> int:
        async with self.db.tx() as s:
            d = await s.get(Mail, draft_id) if draft_id else None
            if d is None or d.owner_pk != owner.id or d.folder != "drafts":
                d = Mail(owner_pk=owner.id, folder="drafts", from_pk=owner.id, is_read=True)
                s.add(d)
            d.to_ids = clean_text(to_text, 120)
            d.subject = clean_text(subject, MAX_SUBJECT)
            d.body = clean_text(body, MAX_BODY)
            d.created_at = utcnow()
            await s.flush()
            return d.id

    async def delete(self, pk: int, mail_id: int) -> bool:
        async with self.db.tx() as s:
            r = await s.execute(delete(Mail).where(Mail.id == mail_id, Mail.owner_pk == pk))
            return (r.rowcount or 0) > 0


@dataclass
class TopicRow:
    topic: Topic
    unread: bool


class BoardService:
    def __init__(self, db: Database, *, per_hour: int = 30) -> None:
        self.db = db
        self.limiter = RateLimiter(per_hour, 3600)

    async def boards(self, include_inactive: bool = False) -> list[tuple[Board, int, int]]:
        """(board, topic count, newest post id)"""
        async with self.db.session() as s:
            q = select(Board).order_by(Board.sort, Board.name)
            if not include_inactive:
                q = q.where(Board.active.is_(True))
            boards = list((await s.execute(q)).scalars())
            stats = dict(((bid, (n, mx)) for bid, n, mx in (await s.execute(
                select(Topic.board_id, func.count(Topic.id), func.max(Topic.last_post_at)).group_by(Topic.board_id))).all()))
            return [(b, stats.get(b.id, (0, None))[0], 0) for b in boards]

    async def board(self, board_id: int) -> Board | None:
        async with self.db.session() as s:
            return await s.get(Board, board_id)

    async def topics(self, board_id: int, member_pk: int | None, search: str = "") -> list[TopicRow]:
        async with self.db.session() as s:
            q = select(Topic).where(Topic.board_id == board_id)
            if search:
                like = f"%{search}%"
                sub = select(Post.topic_id).where(Post.board_id == board_id, Post.body.ilike(like), Post.deleted.is_(False))
                q = q.where(Topic.subject.ilike(like) | Topic.id.in_(sub))
            q = q.order_by(Topic.pinned.desc(), Topic.last_post_at.desc()).limit(500)
            topics = list((await s.execute(q)).unique().scalars())
            reads: dict[int, int] = {}
            latest: dict[int, int] = {}
            if topics:
                ids = [t.id for t in topics]
                latest = dict((await s.execute(select(Post.topic_id, func.max(Post.id)).where(Post.topic_id.in_(ids))
                                               .group_by(Post.topic_id))).all())
                if member_pk:
                    reads = dict((await s.execute(select(BoardRead.topic_id, BoardRead.last_post_id)
                                                  .where(BoardRead.member_pk == member_pk, BoardRead.topic_id.in_(ids)))).all())
            return [TopicRow(t, bool(member_pk) and latest.get(t.id, 0) > reads.get(t.id, 0)) for t in topics]

    async def posts(self, topic_id: int) -> list[Post]:
        async with self.db.session() as s:
            q = select(Post).where(Post.topic_id == topic_id).order_by(Post.number)
            return list((await s.execute(q)).unique().scalars())

    async def topic(self, topic_id: int) -> Topic | None:
        async with self.db.session() as s:
            return await s.get(Topic, topic_id)

    async def mark_read(self, member_pk: int, topic_id: int) -> None:
        async with self.db.tx() as s:
            mx = (await s.execute(select(func.max(Post.id)).where(Post.topic_id == topic_id))).scalar_one() or 0
            r = await s.get(BoardRead, (member_pk, topic_id))
            if r is None:
                s.add(BoardRead(member_pk=member_pk, topic_id=topic_id, last_post_id=mx))
            else:
                r.last_post_id = mx

    def _check_rate(self, author: Member) -> None:
        if not author.is_moderator and not self.limiter.allow(author.member_id):
            raise CommunityError("You are posting too quickly. Please wait a while.")

    async def _next_number(self, s, board_id: int) -> int:
        # Atomic increment: safe with many concurrent posters.
        await s.execute(update(Board).where(Board.id == board_id).values(next_number=Board.next_number + 1))
        return int((await s.execute(select(Board.next_number).where(Board.id == board_id))).scalar_one()) - 1

    async def new_topic(self, author: Member, board_id: int, subject: str, body: str) -> Topic:
        subject = clean_text(subject, MAX_SUBJECT)
        body = clean_text(body, MAX_BODY)
        if not subject or not body:
            raise CommunityError("A subject and a message are both required.")
        self._check_rate(author)
        async with self.db.tx() as s:
            b = await s.get(Board, board_id)
            if b is None or not b.active:
                raise CommunityError("That board is not available.")
            now = utcnow()
            t = Topic(board_id=board_id, subject=subject, author_pk=author.id, created_at=now, last_post_at=now, post_count=1)
            s.add(t)
            await s.flush()
            s.add(Post(topic_id=t.id, board_id=board_id, number=await self._next_number(s, board_id),
                       author_pk=author.id, body=body, created_at=now))
        return t

    async def reply(self, author: Member, topic_id: int, body: str) -> Post:
        body = clean_text(body, MAX_BODY)
        if not body:
            raise CommunityError("The reply is empty.")
        self._check_rate(author)
        async with self.db.tx() as s:
            t = await s.get(Topic, topic_id)
            if t is None:
                raise CommunityError("That topic no longer exists.")
            if t.locked and not author.is_moderator:
                raise CommunityError("This topic has been closed by a moderator.")
            now = utcnow()
            p = Post(topic_id=t.id, board_id=t.board_id, number=await self._next_number(s, t.board_id),
                     author_pk=author.id, body=body, created_at=now)
            s.add(p)
            t.post_count += 1
            t.last_post_at = now
        return p

    async def moderate_post(self, actor: Member, post_id: int, deleted: bool) -> None:
        if not actor.is_moderator:
            raise CommunityError("Moderators only.")
        async with self.db.tx() as s:
            p = await s.get(Post, post_id)
            if p is None:
                return
            p.deleted = deleted
            s.add(AuditLog(actor=actor.member_id, action="board.post_delete" if deleted else "board.post_restore",
                           target=f"post {p.id} #{p.number}"))

    async def set_topic_flags(self, actor: Member, topic_id: int, *, pinned: bool | None = None,
                              locked: bool | None = None) -> None:
        if not actor.is_moderator:
            raise CommunityError("Moderators only.")
        async with self.db.tx() as s:
            t = await s.get(Topic, topic_id)
            if t is None:
                return
            if pinned is not None:
                t.pinned = pinned
            if locked is not None:
                t.locked = locked
            s.add(AuditLog(actor=actor.member_id, action="board.topic_flags", target=f"topic {t.id}",
                           detail=f"pinned={t.pinned} locked={t.locked}"))

    async def delete_topic(self, actor: Member, topic_id: int) -> None:
        if not actor.is_moderator:
            raise CommunityError("Moderators only.")
        async with self.db.tx() as s:
            await s.execute(delete(Topic).where(Topic.id == topic_id))
            s.add(AuditLog(actor=actor.member_id, action="board.topic_delete", target=f"topic {topic_id}"))

    async def featured(self, limit: int = 3) -> list[tuple[Topic, str]]:
        """Most recently active topics, for Today's Highlights."""
        async with self.db.session() as s:
            q = (select(Topic, Board.name).join(Board, Board.id == Topic.board_id).where(Board.active.is_(True))
                 .order_by(Topic.last_post_at.desc()).limit(limit))
            return [(t, n) for t, n in (await s.execute(q)).unique().all()]

    async def save_board(self, actor: Member, board_id: int | None, **fields) -> Board:
        async with self.db.tx() as s:
            b = await s.get(Board, board_id) if board_id else None
            if b is None:
                b = Board(slug=fields.get("slug") or fields["name"].lower().replace(" ", "-")[:24], name=fields["name"])
                s.add(b)
            for k in ("name", "description", "sort", "active"):
                if k in fields:
                    setattr(b, k, fields[k])
            s.add(AuditLog(actor=actor.member_id, action="board.save", target=b.name))
            await s.flush()
            return b
