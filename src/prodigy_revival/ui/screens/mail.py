"""Message Center: member-to-member mail."""

from __future__ import annotations

from ...services.community import CommunityError
from ...term.canvas import BLACK, LIGHTCYAN, LIGHTGRAY, WHITE, YELLOW, wrap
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
    pager,
    push,
    read_menu_key,
)
from ..session import Session
from .common import fmt_time

FOLDERS = {"inbox": "INBOX", "sent": "SENT MESSAGES", "drafts": "DRAFTS"}


def _guest_block(s: Session) -> bool:
    return s.member is None or s.is_guest


class MailMenu(Screen):
    title = "MESSAGE CENTER"
    jump = "MAIL"
    help_topic = "mail"
    show_ad = False

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        if _guest_block(s):
            await message_box(s, "MESSAGE CENTER", "Mail is for members. Type NEW at the sign-on screen to join.")
            return BACK
        while True:
            await s.refresh_mail_count()
            n = s.unread_mail
            items = [MenuItem(f"Read your mail ({n} new)" if n else "Read your mail", "inbox",
                              color=YELLOW if n else WHITE),
                     MenuItem("Write a new message", "write"),
                     MenuItem("Sent messages", "sent"),
                     MenuItem("Drafts", "drafts"),
                     MenuItem("Search your mail", "search"),
                     MenuItem("Member directory", "directory")]
            f = new_frame(s, self.title, jump=self.jump, ad=False, prompt="Choose a number")
            f.canvas.text(2, f.top, f"Mail for {s.member.display_name} ({s.member.member_id})", YELLOW, BODY_BG)
            f.canvas.text(2, f.top + 1, f"Mailbox limit {s.app.settings.mailbox_limit} messages. "
                          "Address mail to a MEMBER ID.", LIGHTGRAY, BODY_BG)
            per = draw_menu(f, items, self.st, y=3)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                s.pop_notices("mail")
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                if r.value == "write":
                    return push(Compose())
                if r.value == "directory":
                    from .misc import MemberDirectory

                    return push(MemberDirectory())
                if r.value == "search":
                    q = await _ask(s, "SEARCH MAIL", "Find messages containing:")
                    if q:
                        return push(Folder("inbox", q))
                    continue
                return push(Folder(r.value))
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


async def _ask(s: Session, title: str, prompt: str, initial: str = "", upper: bool = False, maxlen: int = 60) -> str | None:
    def draw():
        f = new_frame(s, title, ad=False)
        f.canvas.box(6, 7, 68, 6, BLACK, LIGHTGRAY, double=True, title=title[:30])
        f.canvas.text(9, 9, prompt[:60], BLACK, LIGHTGRAY)
        return f

    v = await input_line(s, draw, 9, 10, 60, initial=initial, upper=upper, maxlen=maxlen)
    return v.strip() if v is not None else None


class Folder(Screen):
    help_topic = "mail"
    show_ad = False

    def __init__(self, folder: str, search: str = "") -> None:
        self.folder = folder
        self.search = search
        self.title = FOLDERS[folder] if not search else "MAIL SEARCH"
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        assert s.member is not None
        while True:
            if self.search:
                msgs = []
                for fo in ("inbox", "sent", "drafts"):
                    msgs += await s.app.mail.folder(s.member.id, fo, self.search)
            else:
                msgs = await s.app.mail.folder(s.member.id, self.folder)
            items = []
            for m in msgs:
                who = (m.sender.member_id if m.sender else "?") if m.folder == "inbox" else ("To " + (m.to_ids or "-"))
                flag = "*" if (m.folder == "inbox" and not m.is_read) else " "
                items.append(MenuItem(f"{flag}{fmt_time(s, m.created_at):<12} {who[:16]:<16} {m.subject}"[:70], m.id,
                                      color=YELLOW if flag == "*" else WHITE))
            f = new_frame(s, self.title, jump="MAIL", ad=False, prompt="Choose a message   N=next page   * = unread")
            label = f'Messages containing "{self.search}"' if self.search else f"{len(msgs)} message(s)"
            f.canvas.text(2, f.top, label[:70], LIGHTCYAN, BODY_BG)
            if not items:
                f.canvas.text(4, f.top + 3, "There are no messages here.", WHITE, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, width=74)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                msg = next(m for m in msgs if m.id == r.value)
                if msg.folder == "drafts":
                    return push(Compose(to=msg.to_ids, subject=msg.subject, body=msg.body, draft_id=msg.id))
                return push(ReadMessage(r.value))
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class ReadMessage(Screen):
    title = "READ MESSAGE"
    help_topic = "mail"
    show_ad = False

    def __init__(self, mail_id: int) -> None:
        self.mail_id = mail_id

    async def run(self, s: Session) -> Nav:
        assert s.member is not None
        m = await s.app.mail.get(s.member.id, self.mail_id)
        if m is None:
            return BACK
        await s.refresh_mail_count()
        frm = f"{m.sender.display_name} ({m.sender.member_id})" if m.sender else "(former member)"
        head = [(f"From:    {frm}", LIGHTCYAN), (f"To:      {m.to_ids}", LIGHTCYAN),
                (f"Date:    {fmt_time(s, m.created_at)}", LIGHTCYAN), (f"Subject: {m.subject}", YELLOW),
                ("─" * 76, LIGHTGRAY)]
        body = [(ln, WHITE) for ln in wrap(m.body, 76)]
        r = await pager(s, self.title, head + body, ad=False, jump="MAIL",
                        extra_keys={"r": "reply", "f": "forward", "d": "delete"},
                        prompt="R=reply  F=forward  D=delete  B=back")
        if r == "reply":
            subj = m.subject if m.subject.lower().startswith("re:") else f"Re: {m.subject}"
            quoted = "\n".join("> " + ln for ln in wrap(m.body, 70)[:30])
            to = m.sender.member_id if m.sender else ""
            return Nav("replace", Compose(to=to, subject=subj[:60], body=f"\n\n{frm} wrote:\n{quoted}"))
        if r == "forward":
            subj = f"Fwd: {m.subject}"[:60]
            return Nav("replace", Compose(subject=subj, body=f"\n\n--- Forwarded message from {frm} ---\n{m.body}"))
        if r == "delete":
            if await confirm(s, "DELETE", "Delete this message?"):
                await s.app.mail.delete(s.member.id, m.id)
                return BACK
            return Nav("replace", ReadMessage(self.mail_id))
        return r if isinstance(r, Nav) else BACK


class Compose(Screen):
    title = "WRITE A MESSAGE"
    jump = "WRITE"
    help_topic = "mail"
    show_ad = False

    def __init__(self, to: str = "", subject: str = "", body: str = "", draft_id: int | None = None) -> None:
        self.to, self.subject, self.body, self.draft_id = to, subject, body, draft_id

    async def run(self, s: Session) -> Nav:
        if _guest_block(s):
            await message_box(s, "MESSAGE CENTER", "Mail is for members. Type NEW at the sign-on screen to join.")
            return BACK
        assert s.member is not None
        while True:
            to = await _ask(s, "WRITE A MESSAGE", "To (member IDs, separated by spaces):", self.to, upper=True,
                            maxlen=80)
            if to is None:
                return BACK
            try:
                found, missing = await s.app.mail.resolve(to)
            except CommunityError as e:
                await message_box(s, "MAIL", str(e), error=True)
                continue
            if missing or not found:
                await message_box(s, "MAIL", ("Unknown member ID: " + ", ".join(missing)) if missing else
                                  "Please enter at least one member ID. Use JUMP: DIRECTORY to look one up.", error=True)
                self.to = to
                continue
            self.to = " ".join(m.member_id for m in found)
            break
        subject = await _ask(s, "WRITE A MESSAGE", "Subject:", self.subject, maxlen=60)
        if subject is None:
            return BACK
        self.subject = subject
        names = ", ".join(f"{m.display_name} ({m.member_id})" for m in found)
        action, text = await edit_text(s, "WRITE A MESSAGE", initial=self.body,
                                       header_lines=[f"To: {names}"[:78], f"Subject: {subject}"[:78]])
        self.body = text
        if action == "abort":
            return BACK
        if action == "draft":
            self.draft_id = await s.app.mail.save_draft(s.member, self.to, subject, text, self.draft_id)
            await message_box(s, "MAIL", "Your message was saved in Drafts.")
            return BACK
        try:
            delivered = await s.app.mail.send(s.member, self.to, subject, text, self.draft_id)
        except CommunityError as e:
            await message_box(s, "MAIL", f"{e} Your text was kept as a draft.", error=True)
            self.draft_id = await s.app.mail.save_draft(s.member, self.to, subject, text, self.draft_id)
            return BACK
        for mid in delivered:
            s.app.hub.notify_member(mid, "mail")
        await message_box(s, "MESSAGE SENT", f"Your message was delivered to {', '.join(delivered)}.")
        return BACK

