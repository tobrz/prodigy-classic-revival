"""Bulletin boards: boards, topics, notes and replies."""

from __future__ import annotations

from ...services.community import CommunityError
from ...term.canvas import BLACK, LIGHTCYAN, LIGHTGRAY, LIGHTGREEN, WHITE, YELLOW, wrap
from ..kit import (
    BACK,
    BODY_BG,
    MenuItem,
    MenuState,
    Nav,
    Screen,
    command_for,
    confirm,
    draw_menu,
    edit_text,
    input_line,
    menu_key,
    message_box,
    new_frame,
    note,
    pager,
    push,
    read_menu_key,
)
from ..session import Session
from .common import fmt_time


def _can_post(s: Session) -> bool:
    return s.member is not None and not s.is_guest


async def _ask(s: Session, title: str, prompt: str, maxlen: int = 60) -> str | None:
    def draw():
        f = new_frame(s, title, ad=False)
        f.canvas.box(6, 7, 68, 6, BLACK, LIGHTGRAY, double=True, title=title[:30])
        f.canvas.text(9, 9, prompt[:60], BLACK, LIGHTGRAY)
        return f

    v = await input_line(s, draw, 9, 10, 60, maxlen=maxlen)
    return v.strip() if v is not None else None


class BoardList(Screen):
    title = "BULLETIN BOARDS"
    jump = "BOARDS"
    help_topic = "boards"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        while True:
            boards = await s.app.boards.boards()
            items = [MenuItem(f"{b.name:<24} {b.description}"[:66], b.id, detail=f"{n} topics") for b, n, _ in boards]
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a board   N=next page")
            f.canvas.text(2, f.top, "Member discussions. Be courteous: boards are moderated.", LIGHTCYAN, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, width=74)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                return push(TopicList(r.value))
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class TopicList(Screen):
    help_topic = "boards"
    jump = "BOARDS"

    def __init__(self, board_id: int, search: str = "") -> None:
        self.board_id = board_id
        self.search = search
        self.st = MenuState()
        self.title = "TOPICS"

    async def run(self, s: Session) -> Nav:
        b = await s.app.boards.board(self.board_id)
        if b is None:
            return BACK
        self.title = b.name.upper()[:30]
        while True:
            rows = await s.app.boards.topics(b.id, s.member.id if _can_post(s) else None, self.search)
            items = []
            for row in rows:
                t = row.topic
                flags = ("P" if t.pinned else " ") + ("L" if t.locked else " ") + ("*" if row.unread else " ")
                who = t.author.member_id if t.author else "?"
                items.append(MenuItem(f"{flags} {t.subject[:38]:<38} {who:<9}{t.post_count:>4}"[:66], t.id,
                                      detail=fmt_time(s, t.last_post_at), color=YELLOW if row.unread else WHITE))
            f = new_frame(s, self.title, jump=self.jump,
                          prompt="Choose a topic  W=write new topic  S=search  * unread  P pinned  L closed")
            head = f'Topics containing "{self.search}"' if self.search else b.description
            f.canvas.text(2, f.top, head[:76], LIGHTCYAN, BODY_BG)
            if not items:
                f.canvas.text(4, f.top + 3, "No topics yet. Press W to start the first one!" if not self.search
                              else "Nothing matched your search.", WHITE, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, width=74)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                return push(TopicView(r.value))
            if r == "moved":
                continue
            if k.is_char and k.char.lower() == "w":
                if not _can_post(s):
                    self.st.message = "Posting is for members. Type NEW at sign-on to join."
                    continue
                subject = await _ask(s, "NEW TOPIC", "Subject of your new topic:")
                if not subject:
                    continue
                action, text = await edit_text(s, "NEW TOPIC", header_lines=[f"Board: {b.name}", f"Subject: {subject}"])
                if action != "send":
                    self.st.message = "Your topic was not posted."
                    continue
                try:
                    t = await s.app.boards.new_topic(s.member, b.id, subject, text)
                except CommunityError as e:
                    self.st.message = str(e)
                    continue
                return push(TopicView(t.id))
            if k.is_char and k.char.lower() == "s":
                q = await _ask(s, "SEARCH", "Find topics and notes containing:")
                if q:
                    return push(TopicList(b.id, q))
                continue
            if (nav := command_for(k)) is not None:
                return nav


class TopicView(Screen):
    title = "READING NOTES"
    help_topic = "boards"
    jump = "BOARDS"

    def __init__(self, topic_id: int) -> None:
        self.topic_id = topic_id

    async def run(self, s: Session) -> Nav:
        while True:
            t = await s.app.boards.topic(self.topic_id)
            if t is None:
                return BACK
            b = await s.app.boards.board(t.board_id)
            posts = await s.app.boards.posts(t.id)
            mod = s.member is not None and s.member.is_moderator
            lines: list[tuple[str, int]] = [(t.subject[:76], YELLOW),
                                            (f"{b.name if b else ''}  -  {len(posts)} note(s)"
                                             + ("  -  CLOSED" if t.locked else "") + ("  -  PINNED" if t.pinned else ""),
                                             LIGHTCYAN), ("", WHITE)]
            for p in posts:
                who = f"{p.author.display_name} ({p.author.member_id})" if p.author else "(former member)"
                lines.append((f"#{p.number}  {who}  {fmt_time(s, p.created_at)}"[:76], LIGHTGREEN))
                if p.deleted:
                    lines.append(("   [This note was removed by a moderator.]", LIGHTGRAY))
                else:
                    lines += [("   " + ln, WHITE) for ln in wrap(p.body, 72)]
                lines.append(("", WHITE))
            if _can_post(s):
                await s.app.boards.mark_read(s.member.id, t.id)
            keys = {"r": "reply", "i": "info"}
            hint = "R=reply  I=author info"
            if mod:  # X is EXIT, so moderators delete whole topics with Z
                keys.update({"d": "delete", "k": "pin", "c": "close", "z": "remove"})
                hint += "  D=del note  K=pin  C=close  Z=del topic"
            r = await pager(s, self.title, lines, jump="BOARDS", extra_keys=keys, prompt=hint)
            try:
                if r == "reply":
                    if not _can_post(s):
                        await message_box(s, "BOARDS", "Posting is for members. Type NEW at sign-on to join.")
                        continue
                    if t.locked and not mod:
                        await message_box(s, "BOARDS", "This topic has been closed by a moderator.")
                        continue
                    action, text = await edit_text(s, "REPLY", header_lines=[f"Re: {t.subject}"])
                    if action == "send":
                        await s.app.boards.reply(s.member, t.id, text)
                    continue
                if r == "info":
                    from .misc import MemberProfile

                    num = await _ask(s, "AUTHOR INFO", "Show the author of note number:", 8)
                    p = next((x for x in posts if num and str(x.number) == num.lstrip("#")), None)
                    if p and p.author:
                        return push(MemberProfile(p.author.member_id))
                    continue
                if r == "delete":
                    num = await _ask(s, "REMOVE NOTE", "Note number to remove (or restore):", 8)
                    p = next((x for x in posts if num and str(x.number) == num.lstrip("#")), None)
                    if p:
                        await s.app.boards.moderate_post(s.member, p.id, not p.deleted)
                    continue
                if r == "pin":
                    await s.app.boards.set_topic_flags(s.member, t.id, pinned=not t.pinned)
                    continue
                if r == "close":
                    await s.app.boards.set_topic_flags(s.member, t.id, locked=not t.locked)
                    continue
                if r == "remove":
                    if await confirm(s, "DELETE TOPIC", f'Delete the topic "{t.subject[:30]}" and all its notes?'):
                        await s.app.boards.delete_topic(s.member, t.id)
                        return BACK
                    continue
            except CommunityError as e:
                await message_box(s, "BOARDS", str(e), error=True)
                continue
            return r if isinstance(r, Nav) else BACK
