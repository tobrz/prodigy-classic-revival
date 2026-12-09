"""SHOPPING SIMULATION: a fictional 1990-style catalog. No payments, nothing ships."""

from __future__ import annotations

from ...services.catalog import ShopService
from ...term.canvas import LIGHTCYAN, LIGHTGRAY, LIGHTRED, WHITE, YELLOW, wrap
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
    menu_key,
    message_box,
    new_frame,
    note,
    pager,
    push,
    read_menu_key,
)
from ..session import Session
from .common import fmt_time, money

SIM = "SIMULATION - fictional products; no payment is taken and nothing ships."


class ShopMenu(Screen):
    title = "SHOPPING"
    jump = "SHOP"
    help_topic = "shop"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        while True:
            items = [MenuItem(t, d) for d, t in ShopService.departments()]
            items += [MenuItem("Review your cart", "_cart"), MenuItem("Your order history", "_orders")]
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose a department")
            f.canvas.text(2, f.top, "THE MAIL-ORDER MALL", YELLOW, BODY_BG)
            f.canvas.text(2, f.top + 1, SIM, LIGHTRED, BODY_BG)
            per = draw_menu(f, items, self.st, y=3)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                if r.value == "_cart":
                    return push(Cart())
                if r.value == "_orders":
                    return push(Orders())
                return push(Department(r.value, r.label))
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class Department(Screen):
    help_topic = "shop"
    jump = "SHOP"

    def __init__(self, dept: str, name: str) -> None:
        self.dept = dept
        self.title = name.upper()
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        products = await s.app.shop.products(self.dept)
        items = [MenuItem(p.name, p, detail=money(p.price_cents)) for p in products]
        while True:
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose an item for details")
            f.canvas.text(2, f.top, SIM, LIGHTRED, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, width=74)
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                p = r.value
                lines = [(p.name, YELLOW), (f"Item {p.sku}     Price {money(p.price_cents)}", LIGHTCYAN), ("", WHITE)]
                lines += [(ln, WHITE) for ln in wrap(p.description, 74)]
                lines += [("", WHITE), (SIM, LIGHTGRAY)]
                res = await pager(s, "PRODUCT DETAILS", lines, jump="SHOP", extra_keys={"a": "add"},
                                  prompt="A=add to cart   B=back")
                if res == "add":
                    if s.member is None or s.is_guest:
                        await message_box(s, "SHOPPING", "Guests can browse; members can fill a cart. Type NEW at sign-on.")
                    else:
                        await s.app.shop.add(s.member.id, p.id)
                        await message_box(s, "SHOPPING", f"{p.name} was added to your cart. (JUMP: CART to review.)")
                    continue
                if isinstance(res, Nav) and res.kind != "back":
                    return res
                continue
            if r == "moved":
                continue
            if (nav := command_for(k)) is not None:
                return nav


class Cart(Screen):
    title = "YOUR CART"
    jump = "CART"
    help_topic = "shop"

    def __init__(self) -> None:
        self.st = MenuState()

    async def run(self, s: Session) -> Nav:
        if s.member is None or s.is_guest:
            await message_box(s, "SHOPPING", "Carts are for members. Type NEW at sign-on to join.")
            return BACK
        while True:
            cart = await s.app.shop.cart(s.member.id)
            items = [MenuItem(f"{c.qty} x {c.product.name}"[:56], c, detail=money(c.qty * c.product.price_cents))
                     for c in cart]
            total = sum(c.qty * c.product.price_cents for c in cart)
            f = new_frame(s, self.title, jump=self.jump, prompt="Choose an item to remove   O=place order")
            f.canvas.text(2, f.top, SIM, LIGHTRED, BODY_BG)
            if not items:
                f.canvas.text(4, f.top + 3, "Your cart is empty. Visit the departments in SHOPPING.", WHITE, BODY_BG)
            per = draw_menu(f, items, self.st, y=2, width=74)
            if items:
                f.canvas.text(50, f.bottom - 1, f"Merchandise total {money(total)}".rjust(27), YELLOW, BODY_BG)
            if self.st.message:
                note(f, self.st.message, warn=True)
                self.st.message = ""
            await s.present(f.canvas)
            k = await read_menu_key(s, self.st, 120)
            if k is None or k.name in ("notify", "resize"):
                continue
            r = menu_key(k, items, self.st, per)
            if isinstance(r, MenuItem):
                if await confirm(s, "CART", f"Remove {r.value.product.name[:40]} from your cart?"):
                    await s.app.shop.remove(s.member.id, r.value.product_id)
                continue
            if r == "moved":
                continue
            if k.is_char and k.char.lower() == "o":
                if not items:
                    self.st.message = "Your cart is empty."
                    continue
                ship = "express" if await confirm(s, "SHIPPING", "Use simulated EXPRESS delivery ($12.95)? "
                                                  "Choose N for standard ($4.95).") else "standard"
                if not await confirm(s, "PLACE ORDER", f"Place a SIMULATED order for {money(total)} plus shipping? "
                                     "No payment is taken."):
                    continue
                o = await s.app.shop.checkout(s.member.id, ship)
                if o:
                    await message_box(s, "ORDER PLACED", f"Simulated order #{o.id:06d} for {money(o.total_cents)} "
                                      "is recorded in your order history. Nothing will be charged or shipped - "
                                      "this is part of the 1990 shopping simulation.")
                continue
            if (nav := command_for(k)) is not None:
                return nav


class Orders(Screen):
    title = "ORDER HISTORY"
    jump = "SHOP"
    help_topic = "shop"

    async def run(self, s: Session) -> Nav:
        if s.member is None or s.is_guest:
            return BACK
        orders = await s.app.shop.orders(s.member.id)
        lines: list[tuple[str, int]] = [(SIM, LIGHTRED), ("", WHITE)]
        if not orders:
            lines.append(("You have not placed any simulated orders yet.", WHITE))
        for o in orders:
            lines.append((f"Order #{o.id:06d}   {fmt_time(s, o.created_at)}   {money(o.total_cents)}   ({o.ship_method})",
                          YELLOW))
            for it in o.items:
                lines.append((f"   {it['qty']} x {it['name'][:50]:<50} {money(it['qty'] * it['price_cents']):>10}", WHITE))
            lines.append(("", WHITE))
        lines.append(("Status of every order: SIMULATED - not charged, not shipped.", LIGHTGRAY))
        nav = await pager(s, self.title, lines, jump=self.jump)
        return nav if isinstance(nav, Nav) else BACK

