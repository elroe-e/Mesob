import json
from simlib import *
from bot.miniapp_manage import parse_menu_text as P
shops, items = world(2, 1, 3); S, S2 = shops
OWN, OTHER = 100, 101
# ---- parser
rows, errs = P("Burger 250\nTea - 20 birr\n3. Pizza margherita: 1,200 ETB\nክትፎ 450 ብር\nCoffee 35.6\nBirr 15 Water\nSoup\nFree 0\n  \nExtra 5/-\nBurger 300", [])
got = {r["name"]: r["price"] for r in rows}
ok("simple lines", got["Burger"] == 250 and got["Tea"] == 20)
ok("numbering, commas, currency", got["Pizza margherita"] == 1200)
ok("amharic name and ብር", got["ክትፎ"] == 450)
ok("decimals round", got["Coffee"] == 36)
ok("currency before price", got.get("Water") == 15, str(got))
ok("slash-dash price", got["Extra"] == 5)
why = {e["text"]: e["why"] for e in errs}
ok("no price flagged", why.get("Soup") == "no price")
ok("zero price flagged", why.get("Free 0") == "bad price")
ok("duplicate in same paste flagged", why.get("Burger 300") == "already on the menu")
rows, errs = P("Drinks:\nTea 20\nCola 30\nFood:\nBurger 100", [])
ok("section headers", [(r["name"], r["section"]) for r in rows] == [("Tea", "Drinks"), ("Cola", "Drinks"), ("Burger", "Food")])
rows, errs = P("tea 20\nBun 10", ["Tea"]); ok("existing menu item skipped (case-insens)", [r["name"] for r in rows] == ["Bun"] and errs[0]["why"] == "already on the menu")
rows, errs = P("\n".join(f"Item{i} 10" for i in range(250)), []); ok("paste cap", len(rows) == 200 and any("over 200" in e["why"] for e in errs))
ok("junk price huge", P("Gold 99999999999", [])[1][0]["why"] == "bad price")
ok("html name kept as text", P("<b>x</b> 10", [])[0][0]["name"] == "<b>x</b>")
ok("empty input", P("", []) == ([], []) and P(None, []) == ([], []))
# ---- endpoint: preview then commit
txt = "Drinks:\nTea 20\nCola 30\nFood:\nBurger 100\nBad line\n"
r = call(f"/api/mg/shop/{S}/items/bulk", OWN, {"text": txt}); ok("preview parses", r["code"] == "ok" and len(r["rows"]) == 3 and len(r["errors"]) == 1, str(r))
ok("preview writes nothing", db.val("SELECT COUNT(*) FROM items WHERE shop_id=? AND name='Tea'", (S,)) == 0 and db.val("SELECT COUNT(*) FROM menu_sections WHERE shop_id=? AND name='Drinks'", (S,)) == 0)
r = call(f"/api/mg/shop/{S}/items/bulk", OWN, {"text": txt, "commit": True}); ok("commit adds", r["code"] == "ok" and r["added"] == 3, str(r))
m = call(f"/api/mg/shop/{S}/menu", OWN); by = {i["name"]: i for i in m["items"]}; secs = {x["name"]: x["id"] for x in m["sections"]}
ok("items in right sections", by["Tea"]["section_id"] == secs["Drinks"] and by["Burger"]["section_id"] == secs["Food"] and by["Tea"]["price"] == 20)
ok("sections created once", len(m["sections"]) == 2)
r = call(f"/api/mg/shop/{S}/items/bulk", OWN, {"text": txt, "commit": True}); ok("re-paste adds nothing", r["code"] == "bad" and sorted({e["why"] for e in r["errors"]}) == ["already on the menu", "no price"], str(r))
r = call(f"/api/mg/shop/{S}/items/bulk", OWN, {"text": "Juice 25", "commit": True, "section_id": secs["Drinks"]}); ok("default section used", r["added"] == 1 and {i["name"]: i for i in call(f"/api/mg/shop/{S}/menu", OWN)["items"]}["Juice"]["section_id"] == secs["Drinks"])
r = call(f"/api/mg/shop/{S}/items/bulk", OWN, {"text": "Foreign 25", "commit": True, "section_id": 999999}); ok("foreign section ignored", r["added"] == 1)
ok("other shop owner refused", raw(f"/api/mg/shop/{S}/items/bulk", OTHER, json={"text": "X 5", "commit": True}).status_code == 403)
ok("customer refused", raw(f"/api/mg/shop/{S}/items/bulk", 1000, json={"text": "X 5", "commit": True}).status_code == 403)
ok("admin allowed", call(f"/api/mg/shop/{S}/items/bulk", ADMIN, {"text": "AdminItem 5", "commit": True})["added"] == 1)
ok("garbage body safe", raw(f"/api/mg/shop/{S}/items/bulk", OWN, data="[1,2]", content_type="application/json").status_code == 200)
ok("non-string text safe", call(f"/api/mg/shop/{S}/items/bulk", OWN, {"text": {"a": 1}})["code"] == "ok")
# ---- copy
src = items[S][0]; db.insert("item_variants", item_id=src, name="Large", price_delta=50); db.insert("item_variants", item_id=src, name="Gone", price_delta=5, deleted=1)
db.run("UPDATE items SET description='tasty', old_price=999, is_fasting=1, lead_hours=2, photo_file_id='PH1', stock_mode='count', stock_qty=3, section_id=? WHERE id=?", (secs["Food"], src))
r = call(f"/api/mg/item/{src}/copy", OWN); ok("copy ok", r["code"] == "ok" and r["item"]["name"].endswith("(copy)"), str(r))
n = db.get("items", r["item"]["id"]); o = db.get("items", src)
ok("copy keeps fields", n["price"] == o["price"] and n["description"] == "tasty" and n["old_price"] == 999 and n["is_fasting"] == 1 and n["lead_hours"] == 2 and n["photo_file_id"] == "PH1" and n["section_id"] == secs["Food"])
ok("copy resets stock + available", n["stock_mode"] == "none" and n["stock_qty"] == 0 and n["is_available"] == 1)
ok("copy variants (not deleted ones)", [(v["name"], v["price_delta"]) for v in db.q("SELECT * FROM item_variants WHERE item_id=? AND deleted=0", (n["id"],))] == [("Large", 50)])
ok("original untouched", db.val("SELECT COUNT(*) FROM item_variants WHERE item_id=?", (src,)) == 2 and o["stock_qty"] == 3)
r = call(f"/api/mg/item/{src}/copy", OWN, {"name": "Burger Large"}); ok("copy custom name", r["item"]["name"] == "Burger Large")
ok("copy: other shop refused", raw(f"/api/mg/item/{src}/copy", OTHER, json={}).status_code == 403)
ok("copy: customer refused", raw(f"/api/mg/item/{src}/copy", 1000, json={}).status_code == 403)
ok("copy deleted item refused", (db.run("UPDATE items SET deleted=1 WHERE id=?", (items[S][1],)), raw(f"/api/mg/item/{items[S][1]}/copy", OWN, json={}).status_code)[1] == 403)
finish("test_menu")
