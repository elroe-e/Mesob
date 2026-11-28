"""Admin panel (English)."""
import time

from .. import config, db, i18n
from ..core import cb, state, command, Denied
from ..kb import btn, kb, back_home, nav_row
from ..services import (dispatch, ledger, notify, orders as osvc, payments, promos, ratings, reports,
                        wallet, backup)
from ..util import esc, money, now, fmt_dt, paginate, to_int, gen_code
from ..tg import TgError


def _adm(ctx):
    ctx.require_admin()


def back(target="ad:home"):
    return [btn("⬅️ Admin", target)]


@command("/admin")
def cmd_admin(ctx, arg):
    _adm(ctx)
    ctx.clear_state()
    ctx.send(reports.dashboard(), _home_kb())


def _home_kb():
    return kb([btn("💳 Payments", "ad:pays"), btn("📋 Orders", "ad:ords:0")],
              [btn("🏪 Shops", "ad:shops:0"), btn("🛵 Riders", "ad:riders:0")],
              [btn("👥 Customers", "ad:cust"), btn("🎫 Tickets", "ad:tks:0")],
              [btn("🏷 Promos", "ad:promos"), btn("📣 Broadcast", "ad:bc")],
              [btn("💸 Settlements", "ad:setl"), btn("📈 Profit", "ad:profit:7")],
              [btn("⚙️ Settings", "ad:set:0"), btn("✏️ Messages", "ad:msgs:0")],
              [btn("🚩 Flags", "ad:flags"), btn("🗄 Backup & CSV", "ad:data")],
              [btn("👑 Admins", "ad:admins"), btn("🔄 Refresh", "ad:home")],
              back_home(None))


@cb("ad")
def cb_admin(ctx, act, args):
    _adm(ctx)
    fn = globals().get("a_" + act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def a_home(ctx, args):
    ctx.clear_state()
    ctx.show(reports.dashboard(), _home_kb())


# ----------------------------------------------------------------------------
# Payments
# ----------------------------------------------------------------------------
def a_pays(ctx, args):
    rows = db.q("SELECT p.*, o.code FROM payments p JOIN orders o ON o.id=p.order_id WHERE p.status='pending' ORDER BY p.id")
    if not rows:
        ctx.show("✅ No payments waiting.", kb(back()))
        return
    ctx.toast()
    ctx.send(f"💳 {len(rows)} payment(s) waiting. Screenshots follow:")
    for p in rows[:10]:
        notify.push(ctx.uid, f"Payment #{p['id']} · order #{p['code']} · {p['amount']} birr")
        markup = kb([btn("✅ Approve", f"ad:pok:{p['id']}"), btn("❌ Reject", f"ad:prej:{p['id']}")])
        if p["file_id"]:
            notify.push_photo(ctx.uid, p["file_id"], f"Payment #{p['id']} · {p['amount']} birr", markup)
        else:
            notify.push(ctx.uid, f"Payment #{p['id']} · receipt ID <code>{p['txn_ref']}</code> · {p['amount']} birr", markup)


def _strip_buttons(ctx, text):
    """Replace the review message by a one-line result so buttons cannot be pressed twice."""
    if ctx.is_cb and ctx.msg_id:
        try:
            ctx.tg.edit_reply_markup(ctx.chat_id, ctx.msg_id, None)
        except TgError:
            pass
    ctx.send(text)


def a_pok(ctx, args):
    res = payments.approve(int(args[0]), ctx.uid)
    _strip_buttons(ctx, {"ok": f"✅ Payment #{args[0]} approved.", "handled": "Already handled by another admin.",
                         "gone": "Payment not found."}[res])


def a_prej(ctx, args):
    rows = [[btn(r, f"ad:prr:{args[0]}:{i}")] for i, r in enumerate(payments.REJECT_REASONS)]
    ctx.send(f"Reject payment #{args[0]} — reason:", kb(*rows))


def a_prr(ctx, args):
    res = payments.reject(int(args[0]), ctx.uid, payments.REJECT_REASONS[int(args[1])])
    ctx.show({"ok": f"❌ Payment #{args[0]} rejected, customer notified.", "handled": "Already handled.",
              "gone": "Not found."}[res])


# ----------------------------------------------------------------------------
# Orders
# ----------------------------------------------------------------------------
def a_ords(ctx, args):
    page = int(args[0]) if args else 0
    rows_db = db.q("SELECT o.*, s.name AS sn FROM orders o JOIN shops s ON s.id=o.shop_id ORDER BY "
                   "(o.status IN ('delivered','cancelled')), o.id DESC LIMIT 200")
    chunk, hp, hn = paginate(rows_db, page, 8)
    rows = [[btn(f"#{o['code']} {o['sn'][:14]} · {o['status']}", f"ad:ord:{o['id']}")] for o in chunk]
    rows.append(nav_row("en", page, hp, hn, "ad:ords:{p}"))
    rows.append([btn("🔎 Find by code", "ad:ofind")])
    rows.append(back())
    ctx.show("📋 <b>Orders</b> (active first)", kb(*rows))


def a_ofind(ctx, args):
    ctx.set_state("ad_ofind")
    ctx.show("Send the order code (e.g. 1042):", kb(back("ad:ords:0")))


@state("ad_ofind")
def st_ofind(ctx, m):
    _adm(ctx)
    ctx.clear_state()
    o = db.one("SELECT id FROM orders WHERE code=?", (ctx.text.strip().lstrip("#"),))
    if not o:
        ctx.send("Not found.", kb(back("ad:ords:0")))
        return
    a_ord(ctx, [o["id"]])


def a_ord(ctx, args):
    o = db.get("orders", int(args[0]))
    shop = db.get("shops", o["shop_id"])
    cust = db.get("users", o["customer_id"])
    rider = db.get("riders", o["rider_id"], key="user_id") if o["rider_id"] else None
    text = (f"🧾 <b>#{o['code']}</b> · {esc(shop['name'])} · <b>{o['status']}</b>\n"
            f"👤 {esc(cust['name'])} ({cust['id']}) {esc(o['phone'] or '')}\n"
            f"🛵 {esc(rider['name']) if rider else '—'}\n\n{osvc.item_lines(o['id'])}\n\n"
            f"Items {o['subtotal']} · Delivery {o['delivery_fee']} · Disc {o['discount']} · Tip {o['tip']}\n"
            f"Total {o['total']} · Paid {osvc.paid_amount(o['id'])} · Balance due {o['balance_due']}\n"
            f"Created {fmt_dt(o['created_at'])}" + (f"\nCancel reason: {esc(o['cancel_reason'])}" if o["cancel_reason"] else ""))
    rows = []
    if o["status"] not in ("delivered", "cancelled"):
        rows.append([btn("🛵 Assign rider", f"ad:asg:{o['id']}"), btn("🚫 Cancel+refund", f"ad:ocan:{o['id']}")])
    if o["status"] == "awaiting_balance":
        rows.append([btn("✅ Balance paid (manual)", f"ad:balok:{o['id']}")])
    if o["status"] == "picked_up":
        rows.append([btn("✅ Force delivered", f"ad:fdel:{o['id']}")])
    if o["lat"] is not None:
        from ..util import maps_link
        rows.append([{"text": "📍 Customer location", "url": maps_link(o["lat"], o["lng"])}])
    rows.append([btn("🔄 Refresh", f"ad:ord:{o['id']}"), btn("⬅️ Orders", "ad:ords:0")])
    ctx.show(text, kb(*rows))


def a_asg(ctx, args):
    o = db.get("orders", int(args[0]))
    riders = db.q("SELECT * FROM riders WHERE status='active' ORDER BY online DESC, name")
    rows = [[btn(f"{'🟢' if r['online'] else '⚪'} {r['name']} ({dispatch.active_count(r['user_id'])} active)",
                 f"ad:asgr:{o['id']}:{r['user_id']}")] for r in riders[:20]]
    rows.append([btn("⬅️ Back", f"ad:ord:{o['id']}")])
    ctx.show("Assign to which rider?" if riders else "No active riders.", kb(*rows))


def a_asgr(ctx, args):
    ok = dispatch.assign_manual(int(args[0]), int(args[1]), ctx.uid)
    ctx.toast("Assigned ✅" if ok else "Cannot assign now", not ok)
    a_ord(ctx, [args[0]])


def a_ocan(ctx, args):
    ctx.show("Cancel this order and refund the customer to wallet?",
             kb([btn("Yes, cancel", f"ad:ocany:{args[0]}"), btn("No", f"ad:ord:{args[0]}")]))


def a_ocany(ctx, args):
    osvc.cancel(int(args[0]), "Cancelled by admin", by="admin")
    a_ord(ctx, [args[0]])


def a_balok(ctx, args):
    osvc.balance_paid(int(args[0]))
    db.audit(ctx.uid, "balance_manual", args[0])
    a_ord(ctx, [args[0]])


def a_fdel(ctx, args):
    osvc.deliver(int(args[0]), ctx.uid)
    db.audit(ctx.uid, "force_deliver", args[0])
    a_ord(ctx, [args[0]])


# ----------------------------------------------------------------------------
# Shops
# ----------------------------------------------------------------------------
def a_shops(ctx, args):
    page = int(args[0]) if args else 0
    shops = db.q("SELECT * FROM shops ORDER BY (status='pending') DESC, id DESC")
    chunk, hp, hn = paginate(shops, page, 8)
    icon = {"active": "🟢", "pending": "🆕", "suspended": "⛔", "rejected": "✖️"}
    rows = [[btn(f"{icon.get(s['status'], '')} {s['name']}", f"ad:shop:{s['id']}")] for s in chunk]
    rows.append(nav_row("en", page, hp, hn, "ad:shops:{p}"))
    rows.append([btn("➕ Invite a shop owner", "ad:shinv")])
    rows.append(back())
    ctx.show("🏪 <b>Shops</b>", kb(*rows))


def a_shop(ctx, args):
    s = db.get("shops", int(args[0]))
    sid = s["id"]
    owner = db.get("users", s["owner_id"]) if s["owner_id"] else None
    cm = s["commission_pct"] if s["commission_pct"] is not None else db.setting("default_commission_pct")
    text = (f"🏪 <b>{esc(s['name'])}</b> · {s['status']}\nOwner: {esc(owner['name']) if owner else '—'} ({s['owner_id']})\n"
            f"📞 {esc(s['phone'] or '-')} · Commission: {cm:g}% · Rating {ratings.shop_avg(s):.1f} ({s['rating_count']})\n"
            f"Owed to shop: <b>{ledger.owed('shop', sid)}</b> birr · Featured: {'yes' if s['featured'] else 'no'}")
    rows = []
    if s["status"] == "pending":
        rows.append([btn("✅ Approve", f"ad:shok:{sid}"), btn("❌ Reject", f"ad:shno:{sid}")])
    elif s["status"] == "active":
        rows.append([btn("⛔ Suspend", f"ad:shsus:{sid}")])
    else:
        rows.append([btn("✅ Activate", f"ad:shok:{sid}")])
    rows.append([btn("💯 Commission %", f"ad:shcm:{sid}"), btn("🌟 Feature on/off", f"ad:shfeat:{sid}")])
    rows.append([btn("🌟 Shop of the day", f"ad:shotd:{sid}")])
    rows.append([btn("🏪 Open shop panel", f"sh:p:{sid}")])
    rows.append(back("ad:shops:0"))
    ctx.show(text, kb(*rows))


def a_shok(ctx, args):
    sid = int(args[0])
    s = db.get("shops", sid)
    db.update("shops", "id", sid, status="active")
    db.audit(ctx.uid, "shop_approve", sid)
    if s["owner_id"]:
        notify.push(s["owner_id"], f"🎉 Your shop <b>{esc(s['name'])}</b> is approved! Open the shop panel to add your menu.",
                       kb([btn("🏪 Shop panel", f"sh:p:{sid}")]))
    _strip_buttons(ctx, f"✅ {esc(s['name'])} approved.")


def a_shno(ctx, args):
    sid = int(args[0])
    s = db.get("shops", sid)
    db.update("shops", "id", sid, status="rejected")
    if s["owner_id"]:
        notify.push(s["owner_id"], f"😔 Your shop application for <b>{esc(s['name'])}</b> was not approved. Contact support for details.")
    _strip_buttons(ctx, f"❌ {esc(s['name'])} rejected.")


def a_shsus(ctx, args):
    db.update("shops", "id", int(args[0]), status="suspended")
    a_shop(ctx, args)


def a_shfeat(ctx, args):
    s = db.get("shops", int(args[0]))
    db.update("shops", "id", s["id"], featured=0 if s["featured"] else 1)
    a_shop(ctx, args)


def a_shotd(ctx, args):
    db.set_setting("featured_shop_id", int(args[0]))
    ctx.toast("Shop of the day set ✅")


def a_shcm(ctx, args):
    ctx.set_state("ad_shcm", shop=int(args[0]))
    ctx.show("Send the commission % for this shop (e.g. 12). Send <code>default</code> to use the global rate:", kb(back(f"ad:shop:{args[0]}")))


@state("ad_shcm")
def st_shcm(ctx, m):
    _adm(ctx)
    sid = ctx.sd["shop"]
    txt = ctx.text.strip().lower()
    if txt == "default":
        db.run("UPDATE shops SET commission_pct=NULL WHERE id=?", (sid,))
    else:
        try:
            v = float(txt)
            assert 0 <= v <= 100
        except Exception:
            ctx.send("Send a number between 0 and 100.")
            return
        db.update("shops", "id", sid, commission_pct=v)
    ctx.clear_state()
    a_shop(ctx, [sid])


def a_shinv(ctx, args):
    code = gen_code(8)
    db.insert("invites", code=code, kind="shop", created_by=ctx.uid, created_at=now())
    ctx.send(f"Send this one-time link to the shop owner (their shop is pre-approved):\nhttps://t.me/{config.BOT_USERNAME}?start=inv_{code}")
    ctx.toast()


# ----------------------------------------------------------------------------
# Riders
# ----------------------------------------------------------------------------
def a_riders(ctx, args):
    page = int(args[0]) if args else 0
    riders = db.q("SELECT * FROM riders ORDER BY (status='pending') DESC, online DESC, name")
    chunk, hp, hn = paginate(riders, page, 8)
    icon = {"active": "", "pending": "🆕", "suspended": "⛔", "rejected": "✖️"}
    rows = [[btn(f"{'🟢' if r['online'] else '⚪'}{icon.get(r['status'], '')} {r['name']}", f"ad:rider:{r['user_id']}")] for r in chunk]
    rows.append(nav_row("en", page, hp, hn, "ad:riders:{p}"))
    rows.append([btn("➕ Invite a rider", "ad:rdinv")])
    rows.append(back())
    ctx.show("🛵 <b>Riders</b>", kb(*rows))


def a_rider(ctx, args):
    uid = int(args[0])
    r = db.get("riders", uid, key="user_id")
    text = (f"🛵 <b>{esc(r['name'])}</b> · {r['status']} · {esc(r['vehicle'] or '')}\n📞 {esc(r['phone'] or '')}\n\n"
            + reports.rider_report(uid))
    rows = []
    if r["status"] in ("pending", "suspended", "rejected"):
        rows.append([btn("✅ Approve/Activate", f"ad:rdok:{uid}")])
    if r["status"] == "pending":
        rows.append([btn("❌ Reject", f"ad:rdno:{uid}")])
    if r["status"] == "active":
        rows.append([btn("⛔ Suspend", f"ad:rdsus:{uid}")])
    rows.append(back("ad:riders:0"))
    ctx.show(text, kb(*rows))


def a_rdok(ctx, args):
    uid = int(args[0])
    db.update("riders", "user_id", uid, status="active")
    notify.push(uid, "🎉 You are approved as a rider! Open the rider panel and go online.", kb([btn("🛵 Rider panel", "rd:home")]))
    db.audit(ctx.uid, "rider_approve", uid)
    _strip_buttons(ctx, f"✅ Rider {uid} approved.")


def a_rdno(ctx, args):
    uid = int(args[0])
    db.update("riders", "user_id", uid, status="rejected")
    notify.push(uid, "😔 Your rider application was not approved.")
    _strip_buttons(ctx, f"❌ Rider {uid} rejected.")


def a_rdsus(ctx, args):
    db.update("riders", "user_id", int(args[0]), status="suspended", online=0)
    a_rider(ctx, args)


def a_rdinv(ctx, args):
    code = gen_code(8)
    db.insert("invites", code=code, kind="rider", created_by=ctx.uid, created_at=now())
    ctx.send(f"Send this one-time link to the rider (pre-approved):\nhttps://t.me/{config.BOT_USERNAME}?start=inv_{code}")
    ctx.toast()


# ----------------------------------------------------------------------------
# Customers
# ----------------------------------------------------------------------------
def a_cust(ctx, args):
    ctx.set_state("ad_cust")
    n = db.val("SELECT COUNT(*) FROM users", default=0)
    ctx.show(f"👥 {n} users. Send a Telegram ID, name, @username or phone to find a customer:", kb(back()))


@state("ad_cust")
def st_cust(ctx, m):
    _adm(ctx)
    q = ctx.text.strip().lstrip("@")
    like = f"%{q}%"
    rows = db.q("SELECT * FROM users WHERE CAST(id AS TEXT)=? OR name LIKE ? OR username LIKE ? OR phone LIKE ? LIMIT 8",
                (q, like, like, like))
    ctx.clear_state()
    if not rows:
        ctx.send("No match.", kb(back()))
        return
    ctx.send("Matches:", kb(*[[btn(f"{u['name']} ({u['id']})", f"ad:user:{u['id']}")] for u in rows], back()))


def a_user(ctx, args):
    u = db.get("users", int(args[0]))
    uid = u["id"]
    n = db.val("SELECT COUNT(*) FROM orders WHERE customer_id=? AND status='delivered'", (uid,), default=0)
    spent = db.val("SELECT COALESCE(SUM(total),0) FROM orders WHERE customer_id=? AND status='delivered'", (uid,), default=0)
    text = (f"👤 <b>{esc(u['name'])}</b> (id {uid}) @{esc(u['username'] or '')}\n📞 {esc(u['phone'] or '-')} · lang {u['lang'] or '-'}\n"
            f"Delivered orders: {n} · spent {spent} · cancels {u['cancels']}\nWallet {u['wallet']} · Points {u['points']}\n"
            f"Status: {'⛔ BLOCKED' if u['blocked'] else 'ok'}{' · admin' if u['is_admin'] else ''}")
    rows = [[btn("✅ Unblock" if u["blocked"] else "⛔ Block", f"ad:blk:{uid}"), btn("💰 Adjust wallet", f"ad:wal:{uid}")],
            [btn("✉️ Message", f"ad:dm:{uid}")], back()]
    ctx.show(text, kb(*rows))


def a_blk(ctx, args):
    u = db.get("users", int(args[0]))
    db.update("users", "id", u["id"], blocked=0 if u["blocked"] else 1)
    db.audit(ctx.uid, "block_toggle", u["id"])
    a_user(ctx, args)


def a_wal(ctx, args):
    ctx.set_state("ad_wal", user=int(args[0]))
    ctx.show("Send the amount to add (e.g. 50) or remove (e.g. -50), then optional reason:", kb(back(f"ad:user:{args[0]}")))


@state("ad_wal")
def st_wal(ctx, m):
    _adm(ctx)
    uid = ctx.sd["user"]
    parts = ctx.text.split(None, 1)
    n = to_int(parts[0]) if parts else None
    if n is None or n == 0:
        ctx.send("Send a number like 50 or -50.")
        return
    if n > 0:
        wallet.credit(uid, n, "admin_credit", ref=parts[1] if len(parts) > 1 else "")
        ledger.add("platform", 0, 0, -n, "credit_issued")
    else:
        wallet.debit(uid, -n, "admin_debit")
    db.audit(ctx.uid, "wallet_adjust", f"{uid} {n}")
    ctx.clear_state()
    notify.push(uid, f"💰 Your wallet was adjusted by {n:+d} birr.")
    a_user(ctx, [uid])


def a_dm(ctx, args):
    ctx.set_state("ad_dm", user=int(args[0]))
    ctx.show("Send the message to deliver:", kb(back(f"ad:user:{args[0]}")))


@state("ad_dm")
def st_dm(ctx, m):
    _adm(ctx)
    uid = ctx.sd["user"]
    ctx.clear_state()
    notify.push(uid, f"✉️ <b>Support</b>\n{esc(ctx.text)}")
    ctx.send("Sent ✅", kb(back()))


# ----------------------------------------------------------------------------
# Tickets
# ----------------------------------------------------------------------------
def a_tks(ctx, args):
    page = int(args[0]) if args else 0
    tks = db.q("SELECT t.*, u.name FROM tickets t LEFT JOIN users u ON u.id=t.user_id ORDER BY (t.status='open') DESC, t.id DESC LIMIT 100")
    chunk, hp, hn = paginate(tks, page, 8)
    rows = [[btn(f"{'🔴' if t['status'] == 'open' else '✅'} #{t['id']} {t['kind']} · {t['name'] or t['user_id']}", f"ad:tk:{t['id']}")] for t in chunk]
    rows.append(nav_row("en", page, hp, hn, "ad:tks:{p}"))
    rows.append(back())
    ctx.show("🎫 <b>Tickets</b>", kb(*rows))


def a_tk(ctx, args):
    t = db.get("tickets", int(args[0]))
    o = db.get("orders", t["order_id"]) if t["order_id"] else None
    text = (f"🎫 <b>Ticket #{t['id']}</b> · {t['kind']} · {t['status']}\nFrom user {t['user_id']}"
            + (f" · order #{o['code']} ({o['status']}, {o['total']} birr)" if o else "") + f"\n\n{esc(t['text'])}"
            + (f"\n\nNote: {esc(t['admin_note'])}" if t["admin_note"] else ""))
    rows = []
    if t["status"] == "open":
        rows.append([btn("💬 Reply", f"ad:tkr:{t['id']}"), btn("💰 Refund to wallet", f"ad:tkf:{t['id']}")])
        rows.append([btn("✅ Close", f"ad:tkc:{t['id']}")])
    if o:
        rows.append([btn("🧾 Order", f"ad:ord:{o['id']}")])
    rows.append(back("ad:tks:0"))
    if t["photo_file_id"]:
        ctx.toast()
        notify.push_photo(ctx.uid, t["photo_file_id"], f"Attachment · ticket #{t['id']}")
    ctx.show(text, kb(*rows))


def a_tkr(ctx, args):
    ctx.set_state("ad_tkr", ticket=int(args[0]))
    ctx.show("Send your reply to the customer:", kb(back(f"ad:tk:{args[0]}")))


@state("ad_tkr")
def st_tkr(ctx, m):
    _adm(ctx)
    t = db.get("tickets", ctx.sd["ticket"])
    ctx.clear_state()
    notify.push(t["user_id"], f"🆘 <b>Support · ticket #{t['id']}</b>\n{esc(ctx.text)}")
    db.update("tickets", "id", t["id"], admin_note=ctx.text[:300])
    ctx.send("Sent ✅", kb([btn("🎫 Ticket", f"ad:tk:{t['id']}")]))


def a_tkf(ctx, args):
    ctx.set_state("ad_tkf", ticket=int(args[0]))
    ctx.show("Send the refund amount (birr) to credit to the customer's wallet:", kb(back(f"ad:tk:{args[0]}")))


@state("ad_tkf")
def st_tkf(ctx, m):
    _adm(ctx)
    t = db.get("tickets", ctx.sd["ticket"])
    n = to_int(ctx.text or "")
    if not n or n <= 0:
        ctx.send("Send a positive number.")
        return
    ctx.clear_state()
    wallet.credit(t["user_id"], n, "ticket_refund", ref=f"T{t['id']}")
    ledger.add("platform", 0, t["order_id"], -n, "credit_issued")
    db.update("tickets", "id", t["id"], status="closed", closed_at=now(), admin_note=f"Refunded {n} to wallet")
    notify.push(t["user_id"], f"💰 {n} birr was added to your wallet for ticket #{t['id']}. Sorry for the trouble!")
    db.audit(ctx.uid, "ticket_refund", f"{t['id']} {n}")
    ctx.send("Refunded and closed ✅", kb(back("ad:tks:0")))


def a_tkc(ctx, args):
    db.update("tickets", "id", int(args[0]), status="closed", closed_at=now())
    a_tk(ctx, args)


# ----------------------------------------------------------------------------
# Promos
# ----------------------------------------------------------------------------
def a_promos(ctx, args):
    ps = db.q("SELECT * FROM promos ORDER BY created_at DESC LIMIT 15")
    lines = ["🏷 <b>Promo codes</b>"] + [f"{'🟢' if p['active'] else '⚪'} <code>{p['code']}</code> — {promos.describe(p)}" for p in ps]
    rows = [[btn(f"{'⏸' if p['active'] else '▶️'} {p['code']}", f"ad:ptog:{p['code']}")] for p in ps]
    rows.append([btn("➕ New promo", "ad:pnew")])
    rows.append(back())
    ctx.show("\n".join(lines), kb(*rows))


def a_ptog(ctx, args):
    p = promos.get(args[0])
    db.run("UPDATE promos SET active=? WHERE code=?", (0 if p["active"] else 1, p["code"]))
    a_promos(ctx, [])


def a_pnew(ctx, args):
    ctx.set_state("ad_pnew")
    ctx.show("Send: <code>CODE kind value [min_order] [max_uses] [days] [first]</code>\n"
             "kind = percent | fixed | free_delivery\nExamples:\n<code>WELCOME percent 10</code>\n"
             "<code>FASIKA fixed 50 300 100 7</code>\n<code>FIRST free_delivery 0 0 0 0 first</code>", kb(back("ad:promos")))


@state("ad_pnew")
def st_pnew(ctx, m):
    _adm(ctx)
    p = ctx.text.split()
    if len(p) < 3 or p[1] not in ("percent", "fixed", "free_delivery"):
        ctx.send("Format: CODE kind value ...")
        return
    nums = [to_int(x, 0) for x in p[3:6]] + [0, 0, 0]
    first = 1 if len(p) > 6 and p[6].lower().startswith("first") else 0
    if not promos.create(p[0].upper(), p[1], to_int(p[2], 0), nums[0], nums[1], nums[2], first):
        ctx.send("That code already exists.")
        return
    ctx.clear_state()
    a_promos(ctx, [])


# ----------------------------------------------------------------------------
# Broadcast
# ----------------------------------------------------------------------------
def a_bc(ctx, args):
    ctx.set_state("ad_bc")
    ctx.show("📣 Send the announcement text (HTML allowed). It will be previewed first.", kb(back()))


@state("ad_bc")
def st_bc(ctx, m):
    _adm(ctx)
    if not ctx.text:
        return
    ctx.set_state("ad_bc_ok", text=ctx.text)
    n = db.val("SELECT COUNT(*) FROM users WHERE blocked=0", default=0)
    ctx.send(f"Preview:\n\n{ctx.text}\n\n— to <b>{n}</b> users. Send?",
             kb([btn("✅ Send now", "ad:bcgo"), btn("✖️ Cancel", "ad:home")]))


def a_bcgo(ctx, args):
    text = ctx.sd.get("text")
    ctx.clear_state()
    if not text:
        ctx.toast("Nothing to send", True)
        return
    ok = fail = 0
    for u in db.q("SELECT id FROM users WHERE blocked=0"):
        if notify.to_user(u["id"], text):
            ok += 1
        else:
            fail += 1
        time.sleep(0.04)
    db.audit(ctx.uid, "broadcast", f"{ok} ok {fail} failed")
    ctx.show(f"📣 Sent to {ok} users ({fail} unreachable).", kb(back()))


# ----------------------------------------------------------------------------
# Settlements / profit
# ----------------------------------------------------------------------------
def a_setl(ctx, args):
    rows_l = ledger.unsettled()
    rows = [[btn(f"✅ Paid {r['name']} ({r['amount']})", f"ad:setp:{r['party']}:{r['party_id']}")] for r in rows_l[:20]]
    rows.append(back())
    ctx.show(reports.settlement_text() + "\n\nPay them (Telebirr/bank), then tap to mark as settled:", kb(*rows))


def a_setp(ctx, args):
    party, pid = args[0], int(args[1])
    amt = ledger.settle(party, pid, ctx.uid)
    if party == "shop":
        notify.shop(pid, f"💸 Settlement of <b>{amt}</b> birr has been paid to you.", owner_only=True)
    else:
        notify.push(pid, f"💸 Your payout of <b>{amt}</b> birr has been paid.")
    a_setl(ctx, [])


def a_profit(ctx, args):
    d = int(args[0]) if args else 7
    ctx.show(reports.profit(d), kb([btn("Today", "ad:profit:1"), btn("7d", "ad:profit:7"), btn("30d", "ad:profit:30")], back()))


# ----------------------------------------------------------------------------
# Settings & message overrides
# ----------------------------------------------------------------------------
def a_set(ctx, args):
    page = int(args[0]) if args else 0
    keys = list(db.SETTINGS.keys())
    chunk, hp, hn = paginate(keys, page, 8)
    rows = [[btn(f"{k} = {str(db.setting(k))[:18]}", f"ad:sete:{keys.index(k)}")] for k in chunk]
    rows.append(nav_row("en", page, hp, hn, "ad:set:{p}"))
    rows.append(back())
    ctx.show("⚙️ <b>Settings</b> — tap to edit", kb(*rows))


def a_sete(ctx, args):
    key = list(db.SETTINGS.keys())[int(args[0])]
    default, typ, desc = db.SETTINGS[key]
    ctx.set_state("ad_set", key=key)
    ctx.show(f"<b>{key}</b>\n{esc(desc)}\nCurrent: <code>{esc(str(db.setting(key)))}</code>\nSend the new value:",
             kb(back("ad:set:0")))


@state("ad_set")
def st_set(ctx, m):
    _adm(ctx)
    key = ctx.sd["key"]
    typ = db.SETTINGS[key][1]
    val = ctx.text
    try:
        if typ == "int":
            val = int(float(val))
        elif typ == "float":
            val = float(val)
    except ValueError:
        ctx.send("Send a number.")
        return
    db.set_setting(key, val)
    db.audit(ctx.uid, "setting", f"{key}={val}")
    ctx.clear_state()
    ctx.send(f"✅ {key} = {val}", kb([btn("⚙️ Settings", "ad:set:0")]))


def a_msgs(ctx, args):
    page = int(args[0]) if args else 0
    keys = [k for k in i18n.keys() if not k.startswith("btn_")]
    chunk, hp, hn = paginate(keys, page, 10)
    rows = [[btn(k, f"ad:msge:{keys.index(k)}")] for k in chunk]
    rows.append(nav_row("en", page, hp, hn, "ad:msgs:{p}"))
    rows.append(back())
    ctx.show("✏️ <b>Edit bot messages</b> — pick a message (English or Amharic text can be changed)", kb(*rows))


def a_msge(ctx, args):
    keys = [k for k in i18n.keys() if not k.startswith("btn_")]
    key = keys[int(args[0])]
    cur = i18n.STR[key]
    ctx.show(f"<b>{key}</b>\n\n🇬🇧 {esc(cur.get('en', ''))}\n\n🇪🇹 {esc(cur.get('am', ''))}",
             kb([btn("Edit English", f"ad:msgl:{args[0]}:en"), btn("Edit Amharic", f"ad:msgl:{args[0]}:am")],
                [btn("♻️ Reset to default", f"ad:msgr:{args[0]}")], back("ad:msgs:0")))


def a_msgl(ctx, args):
    keys = [k for k in i18n.keys() if not k.startswith("btn_")]
    ctx.set_state("ad_msg", key=keys[int(args[0])], lang=args[1])
    ctx.show("Send the new text. Keep placeholders like {code} unchanged:", kb(back("ad:msgs:0")))


@state("ad_msg")
def st_msg(ctx, m):
    _adm(ctx)
    sd = ctx.sd
    db.run("INSERT INTO msg_overrides(key, lang, text) VALUES(?,?,?) ON CONFLICT(key, lang) DO UPDATE SET text=excluded.text",
           (sd["key"], sd["lang"], ctx.text))
    i18n.invalidate()
    ctx.clear_state()
    ctx.send("✅ Updated.", kb([btn("✏️ Messages", "ad:msgs:0")]))


def a_msgr(ctx, args):
    keys = [k for k in i18n.keys() if not k.startswith("btn_")]
    db.run("DELETE FROM msg_overrides WHERE key=?", (keys[int(args[0])],))
    i18n.invalidate()
    a_msge(ctx, args)


# ----------------------------------------------------------------------------
# Flags, data, admins
# ----------------------------------------------------------------------------
def a_flags(ctx, args):
    fl = db.q("SELECT f.*, u.name FROM flags f LEFT JOIN users u ON u.id=f.user_id WHERE f.resolved=0 ORDER BY f.id DESC LIMIT 10")
    if not fl:
        ctx.show("🚩 No open flags.", kb(back()))
        return
    lines = [f"#{f['id']} {f['kind']} · {esc(f['name'] or f['user_id'])} ({f['user_id']})\n   {esc(f['detail'])}" for f in fl]
    rows = [[btn(f"✔️ Resolve #{f['id']}", f"ad:flr:{f['id']}"), btn(f"👤 {f['user_id']}", f"ad:user:{f['user_id']}")] for f in fl]
    rows.append(back())
    ctx.show("🚩 <b>Open flags</b>\n" + "\n".join(lines), kb(*rows))


def a_flr(ctx, args):
    db.update("flags", "id", int(args[0]), resolved=1)
    a_flags(ctx, [])


def a_data(ctx, args):
    ctx.show("🗄 Backups & exports", kb([btn("💾 Backup database now", "ad:dbk")],
                                       [btn("📄 Orders CSV (30d)", "ad:csv:orders"), btn("📄 Ledger CSV", "ad:csv:ledger")],
                                       [btn("📄 Users CSV", "ad:csv:users")], back()))


def a_dbk(ctx, args):
    backup.backup_and_send("🗄 Manual backup")
    ctx.toast("Backup sent ✅")


def a_csv(ctx, args):
    kind = args[0]
    data = {"orders": reports.csv_orders, "ledger": reports.csv_ledger, "users": reports.csv_users}[kind]()
    ctx.tg.send_document(ctx.chat_id, data=data, filename=f"{kind}.csv", caption=f"{kind} export")
    ctx.toast()


def a_admins(ctx, args):
    admins = db.q("SELECT id, name FROM users WHERE is_admin=1")
    rows = [[btn(f"❌ {a['name']} ({a['id']})", f"ad:admrm:{a['id']}")] for a in admins if a["id"] not in config.ADMIN_IDS]
    rows.append([btn("➕ Add admin by ID", "ad:admadd")])
    rows.append(back())
    ctx.show("👑 <b>Admins</b>\n" + "\n".join(f"• {esc(a['name'])} ({a['id']})" for a in admins), kb(*rows))


def a_admadd(ctx, args):
    ctx.set_state("ad_admadd")
    ctx.show("Send the Telegram ID of the new admin (they must have started the bot):", kb(back("ad:admins")))


@state("ad_admadd")
def st_admadd(ctx, m):
    _adm(ctx)
    n = to_int(ctx.text or "")
    if not n or not db.get("users", n):
        ctx.send("That user has not started the bot yet.")
        return
    db.update("users", "id", n, is_admin=1)
    db.audit(ctx.uid, "admin_add", n)
    ctx.clear_state()
    a_admins(ctx, [])


def a_admrm(ctx, args):
    uid = int(args[0])
    if uid not in config.ADMIN_IDS:
        db.update("users", "id", uid, is_admin=0)
    a_admins(ctx, [])
