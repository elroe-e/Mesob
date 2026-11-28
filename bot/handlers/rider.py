"""Rider panel: online toggle, offers, pickup, PIN delivery, earnings, issues (English)."""
from .. import db
from ..core import cb, state, hook, rider_of, Denied, HOOKS
from ..kb import btn, kb, back_home, reply_kb, loc_btn, REMOVE
from ..services import dispatch, orders as osvc, reports, tracking, notify
from ..util import esc, now

MAX_PIN_TRIES = 5


def _rider(ctx):
    r = rider_of(ctx.uid)
    if not r or r["status"] not in ("active", "suspended"):
        raise Denied("rider")
    return r


@cb("rd")
def cb_rider(ctx, act, args):
    fn = {"home": rd_home, "on": rd_on, "off": rd_off, "acc": rd_acc, "dec": rd_dec, "pick": rd_pick,
          "done": rd_done, "issue": rd_issue, "drop": rd_drop, "earn": rd_earn, "act": rd_active,
          "o": rd_order}.get(act)
    if fn:
        fn(ctx, args)
    else:
        ctx.toast()


def rd_home(ctx, args):
    r = _rider(ctx)
    if r["status"] == "suspended":
        ctx.show("⛔ Your rider account is suspended. Contact support.", kb(back_home(ctx.lang)))
        return
    active = db.q("SELECT * FROM orders WHERE rider_id=? AND status IN ('preparing','ready','awaiting_balance','picked_up') "
                  "ORDER BY id", (ctx.uid,))
    loc = "📍 location known" if r["lat"] is not None and now() - r["loc_at"] < 900 else "📍 location unknown"
    from ..util import day_bounds, eat_date
    from ..services import ledger
    d0, d1 = day_bounds(eat_date())
    today = db.one("SELECT COUNT(DISTINCT order_id) AS n, COALESCE(SUM(amount),0) AS amt FROM ledger WHERE party='rider' "
                   "AND party_id=? AND created_at>=? AND created_at<?", (ctx.uid, d0, d1))
    text = (f"🛵 <b>{esc(r['name'])}</b>\n{'🟢 ONLINE · receiving offers' if r['online'] else '⚪ Offline · tap Go online to get orders'}\n"
            f"{loc}\n━━━━━━━━━━━━\n"
            f"💵 Today: <b>{today['amt']}</b> birr · {today['n']} deliveries\n"
            f"💸 Waiting for payout: <b>{ledger.owed('rider', ctx.uid)}</b> birr\n"
            f"📦 Active deliveries: <b>{len(active)}</b>")
    rows = [[btn("⚪ Go offline" if r["online"] else "🟢 Go online", "rd:off" if r["online"] else "rd:on")]]
    for o in active:
        rows.append([btn(f"{'🛵' if o['status'] == 'picked_up' else '🏪'} #{o['code']} · {osvc.status_label(o['status'], 'en')}"[:60], f"rd:o:{o['id']}")])
    rows.append([btn("💵 My earnings", "rd:earn")])
    rows.append(back_home(ctx.lang))
    ctx.show(text, kb(*rows))


def rd_on(ctx, args):
    r = _rider(ctx)
    db.update("riders", "user_id", ctx.uid, online=1)
    ctx.send("🟢 You are online. Share your live location so we can offer you nearby orders:\n"
             "📎 → Location → <b>Share Live Location</b> (choose 8 hours).",
             reply_kb([[loc_btn("📍 Send my location")]], one_time=False))
    rd_home(ctx, [])


def rd_off(ctx, args):
    _rider(ctx)
    db.update("riders", "user_id", ctx.uid, online=0)
    ctx.send("⚪ You are offline.", REMOVE)
    rd_home(ctx, [])


def rd_acc(ctx, args):
    _rider(ctx)
    res = dispatch.accept(int(args[0]), ctx.uid)
    msg = {"ok": None, "taken": "Sorry, already taken by another rider.", "busy": "Finish your current delivery first.",
           "gone": "Not available."}[res]
    if msg:
        ctx.toast(msg, True)
        ctx.show(msg)
    else:
        ctx.toast("Accepted ✅")


def rd_dec(ctx, args):
    _rider(ctx)
    dispatch.decline(int(args[0]), ctx.uid)
    ctx.show("Declined.")


def _mine(ctx, oid):
    o = db.get("orders", int(oid))
    if not o or o["rider_id"] != ctx.uid:
        raise Denied("not yours")
    return o


def rd_order(ctx, args):
    o = _mine(ctx, args[0])
    ctx.show(osvc.rider_text(o) + "\n━━━━━━━━━━━━\n" + osvc.progress_text(o, "en"), dispatch.rider_kb(o))


def rd_active(ctx, args):
    rd_home(ctx, [])


def rd_pick(ctx, args):
    o = _mine(ctx, args[0])
    res = osvc.rider_pickup(o["id"], ctx.uid)
    if res == "ok":
        ctx.toast("Picked up ✅")
        o = db.get("orders", o["id"])
        ctx.show("🚚 <b>On the way!</b> Keep your live location on so the customer can follow you.\n"
                 + osvc.rider_text(o), dispatch.rider_kb(o))
    elif res == "balance":
        ctx.toast("The customer has not paid the balance yet. Wait for READY.", True)
    else:
        ctx.toast("Cannot pick up now", True)


def rd_done(ctx, args):
    o = _mine(ctx, args[0])
    if o["status"] != "picked_up":
        ctx.toast("Not on the way", True)
        return
    ctx.set_state("rd_pin", order=o["id"])
    ctx.show(f"🔐 Ask the customer for the 4-digit delivery PIN of order #{o['code']} and type it here:",
             kb([btn("✖️ Cancel", f"rd:o:{o['id']}")]))


@state("rd_pin")
def st_rd_pin(ctx, m):
    o = db.get("orders", ctx.sd.get("order", 0))
    if not o or o["rider_id"] != ctx.uid or o["status"] != "picked_up":
        ctx.clear_state()
        return
    pin = ctx.text.strip()
    if pin == o["pin"]:
        ctx.clear_state()
        if osvc.deliver(o["id"], ctx.uid):
            ctx.send(f"✅ Delivered! You earned <b>{o['rider_pay'] + o['tip']} birr</b>. Thank you!",
                     kb([btn("🛵 Rider panel", "rd:home")]))
        return
    tries = o["pin_attempts"] + 1
    db.update("orders", "id", o["id"], pin_attempts=tries)
    if tries >= MAX_PIN_TRIES:
        ctx.clear_state()
        db.insert("flags", user_id=ctx.uid, kind="pin_attempts", detail=f"order {o['code']}: {tries} wrong PINs",
                  created_at=now())
        notify.admins(f"🚩 Rider {ctx.uid} entered {tries} wrong PINs on order #{o['code']}. Check with customer.")
        ctx.send("Too many wrong attempts. Support has been notified.", kb([btn("⬅️ Back", f"rd:o:{o['id']}")]))
    else:
        ctx.send(f"❌ Wrong PIN ({MAX_PIN_TRIES - tries} tries left). Ask the customer again.")


def rd_issue(ctx, args):
    o = _mine(ctx, args[0])
    ctx.set_state("rd_issue", order=o["id"])
    ctx.show("⚠️ Describe the problem (customer not answering, wrong address, shop delay…):",
             kb([btn("✖️ Cancel", f"rd:o:{o['id']}")]))


@state("rd_issue")
def st_rd_issue(ctx, m):
    if not ctx.text:
        return
    o = db.get("orders", ctx.sd["order"])
    ctx.clear_state()
    tid = db.insert("tickets", user_id=ctx.uid, order_id=o["id"], kind="rider_issue", text=ctx.text[:500], created_at=now())
    notify.admins(f"🎫 <b>Rider issue #{tid}</b> · order #{o['code']}\n{esc(ctx.text)}", kb([btn("🛠 Open ticket", f"ad:tk:{tid}")]))
    ctx.send("✅ Sent to support.", kb([btn("⬅️ Back", f"rd:o:{o['id']}")]))


def rd_drop(ctx, args):
    o = _mine(ctx, args[0])
    if dispatch.unassign(o["id"], ctx.uid, "rider dropped"):
        ctx.show("↩️ Released. Thanks for telling us early.", kb([btn("🛵 Rider panel", "rd:home")]))
    else:
        ctx.toast("Cannot release now", True)


def rd_earn(ctx, args):
    _rider(ctx)
    ctx.show(reports.rider_report(ctx.uid), kb(back_home(ctx.lang, "rd:home")))


# ---- location hooks ----------------------------------------------------------
def rider_location(ctx, m):
    r = rider_of(ctx.uid)
    if not r or r["status"] != "active":
        return
    loc = m["location"]
    tracking.on_rider_location(ctx.uid, loc["latitude"], loc["longitude"])
    if not r["online"]:
        db.update("riders", "user_id", ctx.uid, online=1)
    ctx.send("📍 Location updated.", kb([btn("🛵 Rider panel", "rd:home")]))


HOOKS["rider_location"] = rider_location


@hook("edited_location")
def edited_loc(ctx, m):
    r = rider_of(ctx.uid)
    if r and r["status"] == "active":
        loc = m["location"]
        tracking.on_rider_location(ctx.uid, loc["latitude"], loc["longitude"])
