"""Accounts, security controls, mail and bulletin boards."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from prodigy_revival.db.models import AuditLog, LoginEvent, Member
from prodigy_revival.services.accounts import MEMBER_ID_RE, new_member_id
from prodigy_revival.services.community import CommunityError, clean_text
from prodigy_revival.services.security import RateLimiter, password_problem


def test_member_id_format():
    for _ in range(200):
        assert MEMBER_ID_RE.match(new_member_id("Pat Smith"))
    assert new_member_id("Pat").startswith("PA")


def test_password_policy():
    assert password_problem("short")
    assert password_problem("aaaaaaaaaa")  # too simple
    assert password_problem(" leading-space")
    assert password_problem("good-password-1") is None


def test_rate_limiter():
    rl = RateLimiter(3, 60)
    assert all(rl.allow("ip") for _ in range(3))
    assert not rl.allow("ip")
    assert rl.allow("other")


async def test_register_and_authenticate(app):
    m = await app.accounts.register("Pat Smith", "correct-horse-1")
    assert MEMBER_ID_RE.match(m.member_id)
    assert m.password_hash.startswith("$argon2id$")
    assert "correct-horse-1" not in m.password_hash
    ok = await app.accounts.authenticate(m.member_id.lower(), "correct-horse-1", ip="1.2.3.4")
    assert ok.member is not None and ok.member.session_count == 1
    bad = await app.accounts.authenticate(m.member_id, "wrong-password", ip="1.2.3.4")
    assert bad.member is None
    unknown = await app.accounts.authenticate("ZZZZ99Z", "whatever-pass", ip="1.2.3.4")
    assert unknown.member is None and unknown.message == bad.message  # no account enumeration
    async with app.db.session() as s:
        events = list((await s.execute(select(LoginEvent))).scalars())
    assert [e.success for e in events] == [True, False, False]
    assert all("correct-horse" not in (e.detail + e.attempted_id) for e in events)


async def test_lockout_after_failures(app):
    m = await app.accounts.register("Lock Test", "right-password-1")
    for _ in range(app.accounts.max_failures):
        assert (await app.accounts.authenticate(m.member_id, "nope-nope-nope")).member is None
    r = await app.accounts.authenticate(m.member_id, "right-password-1")
    assert r.member is None and "locked" in r.message
    async with app.db.session() as s:
        assert (await s.execute(select(AuditLog).where(AuditLog.action == "member.lockout"))).first()


async def test_suspended_member_cannot_sign_on(app):
    m = await app.accounts.register("Sus Pended", "right-password-1")
    await app.accounts.update(m.id, actor="SYSOP01A", status="suspended")
    r = await app.accounts.authenticate(m.member_id, "right-password-1")
    assert r.member is None and "suspended" in r.message


async def test_password_change_and_admin_reset(app):
    m = await app.accounts.register("Pw Change", "first-password-1")
    assert await app.accounts.change_password(m.id, "wrong-old-pass", "second-password-2")
    assert await app.accounts.change_password(m.id, "first-password-1", "second-password-2") is None
    temp = await app.accounts.admin_reset_password("SYSOP01A", m.member_id)
    r = await app.accounts.authenticate(m.member_id, temp)
    assert r.member is not None and r.member.must_change_password


async def test_registration_validation(app):
    with pytest.raises(ValueError):
        await app.accounts.register("x", "good-password-1")
    with pytest.raises(ValueError):
        await app.accounts.register("Valid Name", "short")


def test_clean_text_strips_terminal_injection():
    assert clean_text("hi\x1b[2Jthere\x07\x9b", 100) == "hi[2Jthere"
    assert clean_text("a\nb", 100) == "a\nb"


async def test_mail_delivery_folders_and_isolation(app):
    a = await app.accounts.register("Alice Able", "alice-password-1")
    b = await app.accounts.register("Bob Baker", "bob-password-12")
    c = await app.accounts.register("Cat Carter", "cat-password-12")
    delivered = await app.mail.send(a, f"{b.member_id} {c.member_id.lower()}", "Hello", "First message\x1b[31m")
    assert set(delivered) == {b.member_id, c.member_id}
    assert await app.mail.unread_count(b.id) == 1
    inbox = await app.mail.folder(b.id, "inbox")
    assert inbox[0].subject == "Hello" and "\x1b" not in inbox[0].body
    assert (await app.mail.folder(a.id, "sent"))[0].to_ids.split() == [b.member_id, c.member_id]
    # Bob cannot open Alice's copy
    sent_id = (await app.mail.folder(a.id, "sent"))[0].id
    assert await app.mail.get(b.id, sent_id) is None
    msg = await app.mail.get(b.id, inbox[0].id)
    assert msg is not None and await app.mail.unread_count(b.id) == 0
    assert len(await app.mail.folder(b.id, "inbox", "first")) == 1
    assert await app.mail.delete(b.id, msg.id)
    assert await app.mail.folder(b.id, "inbox") == []


async def test_mail_errors_drafts_and_limits(app):
    a = await app.accounts.register("Alice Able", "alice-password-1")
    b = await app.accounts.register("Bob Baker", "bob-password-12")
    with pytest.raises(CommunityError, match="Unknown"):
        await app.mail.send(a, "NOPE00A", "x", "y")
    with pytest.raises(CommunityError):
        await app.mail.send(a, b.member_id, "x", "   ")
    d = await app.mail.save_draft(a, b.member_id, "Draft", "unfinished")
    assert (await app.mail.folder(a.id, "drafts"))[0].id == d
    await app.mail.send(a, b.member_id, "Draft", "finished", draft_id=d)
    assert await app.mail.folder(a.id, "drafts") == []
    app.mail.mailbox_limit = 2
    await app.mail.send(a, b.member_id, "2", "two")
    with pytest.raises(CommunityError, match="full"):
        await app.mail.send(a, b.member_id, "3", "three")
    app.mail.limiter = RateLimiter(1, 3600)
    app.mail.mailbox_limit = 100
    await app.mail.send(a, b.member_id, "ok", "ok")
    with pytest.raises(CommunityError, match="too many"):
        await app.mail.send(a, b.member_id, "spam", "spam")


async def test_boards_topics_replies_unread_and_numbering(app):
    a = await app.accounts.register("Alice Able", "alice-password-1")
    b = await app.accounts.register("Bob Baker", "bob-password-12")
    board = (await app.boards.boards())[0][0]
    t = await app.boards.new_topic(a, board.id, "First topic", "Hello board")
    rows = await app.boards.topics(board.id, b.id)
    assert rows[0].unread
    await app.boards.mark_read(b.id, t.id)
    assert not (await app.boards.topics(board.id, b.id))[0].unread
    await app.boards.reply(b, t.id, "A reply")
    assert (await app.boards.topics(board.id, a.id))[0].unread
    posts = await app.boards.posts(t.id)
    assert [p.number for p in posts] == [1, 2]
    assert len(await app.boards.topics(board.id, a.id, "reply")) == 1


async def test_concurrent_posting_gets_unique_numbers(app):
    members = [await app.accounts.register(f"Poster {i}", f"poster-password-{i}x") for i in range(20)]
    board = (await app.boards.boards())[0][0]
    t = await app.boards.new_topic(members[0], board.id, "Busy topic", "start")
    await asyncio.gather(*(app.boards.reply(m, t.id, f"reply from {m.member_id}") for m in members))
    numbers = [p.number for p in await app.boards.posts(t.id)]
    assert len(numbers) == 21 and len(set(numbers)) == 21


async def test_moderation_requires_role(app):
    a = await app.accounts.register("Alice Able", "alice-password-1")
    board = (await app.boards.boards())[0][0]
    t = await app.boards.new_topic(a, board.id, "Topic", "body")
    with pytest.raises(CommunityError):
        await app.boards.set_topic_flags(a, t.id, locked=True)
    mod = await app.accounts.register("Mo Derator", "moder-password-1", role="moderator")
    await app.boards.set_topic_flags(mod, t.id, locked=True, pinned=True)
    with pytest.raises(CommunityError, match="closed"):
        await app.boards.reply(a, t.id, "late reply")
    post = (await app.boards.posts(t.id))[0]
    await app.boards.moderate_post(mod, post.id, True)
    assert (await app.boards.posts(t.id))[0].deleted


async def test_shop_is_simulated(app):
    m = await app.accounts.register("Shop Per", "shopper-pass-1")
    p = (await app.shop.products("computers"))[0]
    await app.shop.add(m.id, p.id, 2)
    o = await app.shop.checkout(m.id, "standard")
    assert o is not None and o.total_cents == 2 * p.price_cents + 495
    assert await app.shop.cart(m.id) == []
    assert await app.shop.checkout(m.id, "standard") is None


async def test_seed_does_not_overwrite(app):
    from prodigy_revival.services.catalog import seed

    assert await seed(app.db) == {"boards": 0, "ads": 0, "products": 0}


async def test_members_persist_across_app_restart(settings):
    from conftest import offline_transport
    from prodigy_revival.app import App

    a1 = App(settings, transport=offline_transport())
    await a1.startup(run_jobs=False)
    m = await a1.accounts.register("Per Sistent", "persist-pass-1")
    await a1.shutdown()
    a2 = App(settings, transport=offline_transport())
    await a2.startup(run_jobs=False)
    assert (await a2.accounts.authenticate(m.member_id, "persist-pass-1")).member is not None
    async with a2.db.session() as s:
        assert (await s.execute(select(Member).where(Member.member_id == m.member_id))).scalar_one()
    await a2.shutdown()


async def test_sysop_from_password_file_must_change(tmp_path):
    from conftest import make_settings, offline_transport

    from prodigy_revival.app import App

    pw = tmp_path / "pw"
    pw.write_text("initial-sysop-pass-1\n")
    a = App(make_settings(tmp_path, admin_initial_password_file=pw), transport=offline_transport())
    await a.startup(run_jobs=False)
    r = await a.accounts.authenticate("SYSOP01A", "initial-sysop-pass-1")
    assert r.member is not None and r.member.role == "sysop" and r.member.must_change_password
    await a.shutdown()
