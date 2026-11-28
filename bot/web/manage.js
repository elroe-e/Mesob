/* Manage screens: shop owner panel + admin panel. Loaded after index.html's main script. English only. */
(function () {
  const M = { mode: null, shop: null, tab: null, me: null, adtab: "home", rtab: "jobs" };
  const ADMORE = ["tix", "riders", "settle", "sett"], SUBT = { tix: "Tickets", riders: "Riders", settle: "Payouts", sett: "Settings" };
  const ST = { awaiting_shop: "🔔", preparing: "👨‍🍳", awaiting_balance: "💳", ready: "✅", picked_up: "🛵", awaiting_payment: "⏳", payment_review: "🔎" };
  const h = (s) => esc(String(s == null ? "" : s));

  async function loadMe() { M.me = await api("/api/mg/me"); S.manage = M.me.shops.length > 0 || M.me.admin || M.me.rider; return M.me; }
  window.loadManage = loadMe;

  async function upload(path, file) {
    busyOn();
    try {
      const blob = await downscale(file);
      const fd = new FormData(); fd.append("file", blob, "p.jpg");
      const r = await fetch(path, { method: "POST", headers: { "X-Init-Data": initData() }, body: fd });
      return await r.json();
    } finally { busyOff(); }
  }
  function pickPhoto(path, done) {
    const f = document.createElement("input"); f.type = "file"; f.accept = "image/*";
    f.onchange = async () => {
      if (!f.files[0]) return;
      try { const j = await upload(path, f.files[0]); if (j.code === "ok") { toast("Photo saved ✅"); done(j); } else toast("Could not use that file"); }
      catch (e) { toast("Upload failed"); }
    };
    f.click();
  }
  const sheet = (inner) => {
    closeSheet(); const el = document.createElement("div"); el.className = "sheet-bg";
    el.innerHTML = `<div class="sheet"><div class="in" style="padding-top:10px"><div class="shead"><button class="chip" id="sback" style="display:none">‹ Back</button><span style="flex:1"></span><button class="chip sx" id="sx" aria-label="Close">✕</button></div>${inner}</div></div>`;
    el.onclick = (e) => { if (e.target === el) closeSheet(); };
    el.querySelector("#sx").onclick = closeSheet;
    el.querySelector("#sback").onclick = () => window.sheetBack();
    document.body.appendChild(el); return el;
  };
  // make a sheet "go back" to its parent instead of closing
  const withParent = (el, fn) => { el._parent = fn; el.querySelector("#sback").style.display = ""; return el; };
  const field = (id, label, val, type, ph) => `<label class="sub" style="display:block;margin-top:10px">${label}</label><input class="field" style="margin-top:4px" id="${id}" type="${type || "text"}" ${type === "number" ? 'inputmode="numeric"' : ""} value="${h(val)}" placeholder="${h(ph || "")}">`;
  const sw = (id, on) => `<button class="sw ${on ? "on" : ""}" id="${id}" data-on="${on ? 1 : 0}"><i></i></button>`;
  function bindSw(root) { root.querySelectorAll(".sw").forEach((b) => b.onclick = () => { const on = b.dataset.on === "1" ? 0 : 1; b.dataset.on = on; b.classList.toggle("on", !!on); }); }
  const val = (root, id) => root.querySelector("#" + id).value;
  const num = (root, id) => root.querySelector("#" + id).value.trim();
  async function act(path, data, okMsg) {
    try { const j = await api(path, data); if (j.code && j.code !== "ok") { toast(j.code === "handled" ? "Already handled" : j.field ? "Check the " + j.field.replace("_", " ") : "Not possible"); return j; } if (okMsg) toast(okMsg); haptic("medium"); return j; }
    catch (e) { toast("Something went wrong (" + String(e.message || e).slice(0, 80) + ")"); return { code: "err" }; }
  }

  // ---------------------------------------------------------------- shell
  window.vManage = async function () {
    if (!M.me) await loadMe();
    if (!S.manage) { $("#app").innerHTML = ""; chrome(`<div class="topbar"><h1>Manage</h1></div><div class="empty"><div class="bigic">${ic("manage")}</div>You have no shop or admin access.</div>`); return; }
    if (!M.mode) {
      let last = ""; try { last = localStorage.getItem("mg_mode") || ""; } catch (e) {}
      const [lm, ls] = last.split(":"), okMode = (lm === "admin" && M.me.admin) || (lm === "rider" && M.me.rider) || (lm === "shop" && M.me.shops.some((x) => x.id === +ls));
      M.mode = okMode ? lm : M.me.admin ? "admin" : M.me.shops.length ? "shop" : "rider";
      M.shop = M.mode === "shop" && okMode ? +ls : M.me.shops.length ? M.me.shops[0].id : null; M.tab = "orders"; M.rtab = "jobs"; M.adtab = "home";
    }
    try { localStorage.setItem("mg_mode", M.mode + (M.mode === "shop" ? ":" + M.shop : "")); } catch (e) {}
    const nModes = M.me.shops.length + (M.me.admin ? 1 : 0) + (M.me.rider ? 1 : 0);
    const tabs = M.mode === "shop"
      ? [["orders", "Orders", "orders"], ["menu", "Menu", "book"], ["shop", "Shop", "gear"]]
      : M.mode === "rider" ? [["jobs", "Deliveries", "bike"], ["earn", "Earnings", "wallet"]]
      : [["home", "Overview", "chart"], ["pays", "Payments", "card"], ["ords", "Orders", "orders"], ["shops", "Shops", "store"], ["more", "More", "dots"]];
    const cur_ = M.mode === "shop" ? M.tab : M.mode === "rider" ? M.rtab : M.adtab;
    const subpage = M.mode === "admin" && ADMORE.includes(M.adtab);
    const hl = subpage ? (M.from || "more") : cur_;
    const title = M.mode === "shop" ? ((M.me.shops.find((x) => x.id === M.shop) || {}).name || "Shop") : M.mode === "rider" ? "Rider" : subpage ? SUBT[M.adtab] : "Admin";
    const nav = `<div class="nav">${tabs.map((t) => `<button class="${hl === t[0] ? "on" : ""}" data-mt="${t[0]}"><span class="ico">${ic(t[2])}</span>${t[1]}<span class="badge" id="bd-${t[0]}"></span></button>`).join("")}</div>`;
    chrome(`<div class="topbar"><button class="iconbtn" id="mx" aria-label="${subpage ? "Back" : "Customer app"}">${ic(subpage ? "back" : "home")}</button><h1>${h(title)}</h1>${nModes > 1 ? `<button class="chip" id="msw">${ic("sliders", "sm")} Switch</button>` : ""}</div>
      <div id="mbody"><div class="skeleton"></div></div>`, { nobar: true, navHtml: nav });
    $("#mx").onclick = () => subpage ? window.manageBack() : setTab("home");
    const msw = $("#msw"); if (msw) msw.onclick = () => {
      const el = sheet(`<h3 style="margin:0 0 6px">Switch panel</h3>${M.me.shops.map((x) => `<div class="mi" data-shop="${x.id}"><div class="ib">${ic("store", "sm")}</div><b>${h(x.name)}</b>${M.mode === "shop" && M.shop === x.id ? `<span class="go">${ic("check", "sm")}</span>` : ""}</div>`).join("")}
        ${M.me.rider ? `<div class="mi" data-rider="1"><div class="ib">${ic("bike", "sm")}</div><b>Rider</b>${M.mode === "rider" ? `<span class="go">${ic("check", "sm")}</span>` : ""}</div>` : ""}
        ${M.me.admin ? `<div class="mi" data-admin="1"><div class="ib">${ic("gear", "sm")}</div><b>Admin</b>${M.mode === "admin" ? `<span class="go">${ic("check", "sm")}</span>` : ""}</div>` : ""}`);
      el.querySelectorAll("[data-shop]").forEach((b) => b.onclick = () => { closeSheet(); M.ret = null; M.mode = "shop"; M.shop = +b.dataset.shop; M.tab = "orders"; render(); });
      el.querySelectorAll("[data-rider]").forEach((b) => b.onclick = () => { closeSheet(); M.ret = null; M.mode = "rider"; M.rtab = "jobs"; render(); });
      el.querySelectorAll("[data-admin]").forEach((b) => b.onclick = () => { closeSheet(); M.ret = null; M.mode = "admin"; M.adtab = "home"; render(); });
    };
    document.querySelectorAll(".nav [data-mt]").forEach((b) => b.onclick = () => { M.ret = null; M.from = null; if (M.mode === "shop") M.tab = b.dataset.mt; else if (M.mode === "rider") M.rtab = b.dataset.mt; else M.adtab = b.dataset.mt; render(); });
    await fill($("#mbody"), false);
  };
  // Fill the page body for the current tab. `quiet` = auto-refresh: keep the old content on screen until the new data arrives.
  async function fill(body, quiet) {
    const mark = ++M.fill;
    try {
      if (M.mode === "shop") await ({ orders: shopOrders, menu: shopMenu, shop: shopSettings }[M.tab])(body);
      else if (M.mode === "rider") await ({ jobs: riderJobs, earn: riderEarn }[M.rtab])(body);
      else await ({ home: adHome, pays: adPays, ords: adOrders, tix: adTickets, shops: adShops, riders: adRiders, more: adMore, settle: adPayouts, sett: adSettings }[M.adtab])(body);
    } catch (e) {
      if (quiet || mark !== M.fill || !body.isConnected) return;  // keep what is on screen; the next refresh tries again
      body.innerHTML = `<div class="empty"><div class="bigic">${ic("flag")}</div>Could not load this page.<div class="sub" style="margin:6px 0 12px">${h(String(e.message || e).slice(0, 80))}</div><button class="btn" id="retry">Try again</button></div>`;
      $("#retry").onclick = () => render();
    }
  }
  M.fill = 0;
  // Re-load only the page body (no flicker, scroll position kept). Used after actions and by the auto-refresh timer.
  const refresh = async () => {
    const body = $("#mbody");
    if (!body || body.querySelector(".skeleton")) return render();
    clearInterval(poll); poll = null;
    const y = window.scrollY; await fill(body, true); if (body.isConnected) window.scrollTo(0, y);
  };
  // Telegram back button inside Manage: go to the panel's first tab, or back to where we came from
  window.manageBack = function () {
    if (!S.stack.length || S.stack[S.stack.length - 1].screen !== "manage") return false;
    if (M.ret) { const r = M.ret; M.ret = null; Object.assign(M, r); render(); return true; }
    if (M.mode === "shop" && M.tab !== "orders") { M.tab = "orders"; render(); return true; }
    if (M.mode === "rider" && M.rtab !== "jobs") { M.rtab = "jobs"; render(); return true; }
    if (M.mode === "admin" && ADMORE.includes(M.adtab)) { M.adtab = M.from || "more"; M.from = null; render(); return true; }
    if (M.mode === "admin" && M.adtab !== "home") { M.adtab = "home"; render(); return true; }
    return false;
  };
  window.manageCanBack = () => !!(S.stack.length && S.stack[S.stack.length - 1].screen === "manage" && (M.ret || (M.mode === "shop" && M.tab !== "orders") || (M.mode === "rider" && M.rtab !== "jobs") || (M.mode === "admin" && M.adtab !== "home")));
  const every = (ms, fn) => { poll = setInterval(() => { if (document.hidden || $(".sheet-bg") || ["INPUT", "TEXTAREA"].includes(document.activeElement && document.activeElement.tagName)) return; fn(); }, ms); };

  // ---------------------------------------------------------------- shop: orders
  async function shopOrders(body) {
    const d = await api("/api/mg/shop/" + M.shop), s = d.shop;
    const newN = d.orders.filter((o) => o.status === "awaiting_shop").length;
    const status = s.status !== "active" ? `<span class="pill warn">⏳ ${h(s.status)} — waiting for approval</span>` : s.is_open && s.accepting ? `<span class="pill open">Open for orders</span>` : `<span class="pill shut">${h(s.is_open ? s.reason : "Closed")}</span>`;
    const card = (o) => `<div class="card mord ${o.status === "awaiting_shop" ? "new" : ""}">
      <div style="display:flex;justify-content:space-between;align-items:center"><b>${ST[o.status] || "•"} #${h(o.code)}</b><span class="sub">${o.age} min ago</span></div>
      <div class="sub">${h(o.label)}${o.prep ? ` · prep ${o.prep} min` : ""}${o.rider ? ` · 🛵 ${h(o.rider)}` : ""}</div>
      <div style="margin:8px 0">${o.items.map((i) => `<div><b>${i.qty}×</b> ${h(i.name)}${i.variant ? ` <span class="sub">(${h(i.variant)})</span>` : ""}${i.note ? `<div class="sub">📝 ${h(i.note)}</div>` : ""}</div>`).join("")}</div>
      ${o.note ? `<div class="sub">📝 ${h(o.note)}</div>` : ""}${o.scheduled ? `<div class="pill warn">🗓 ${h(o.scheduled)}</div>` : ""}
      <div class="sub">👤 ${h(o.customer)} · 📍 ${o.km} km · you get <b>${o.share}</b> birr${o.balance_due ? ` · balance ${o.balance_due} due` : ""}</div>
      ${o.status === "awaiting_shop" ? `<div style="display:flex;gap:8px;margin-top:10px"><button class="btn" data-acc="${o.id}">✅ Accept</button><button class="btn ghost" data-rej="${o.id}">✖ Reject</button></div>` : ""}
      ${o.status === "preparing" ? `<button class="btn" style="margin-top:10px" data-ready="${o.id}">🍽 Mark ready</button>` : ""}</div>`;
    body.innerHTML = `<div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><div><b>${h(s.name)}</b><div style="margin-top:4px">${status}</div></div>
      <div style="text-align:right"><div class="sub">Open</div>${sw("tog", s.is_open)}</div></div>
      <div class="stats"><div><b>${d.today.delivered}</b><span>delivered today</span></div><div><b>${d.today.earned}</b><span>birr earned</span></div><div><b>${d.owed}</b><span>we owe you</span></div></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px"><button class="chip" id="busy">🔥 Busy mode${s.busy_extra ? ` (+${s.busy_extra} min)` : ""}${s.paused ? " · paused" : ""}</button></div></div>
      ${newN ? `<div class="group">🔔 ${newN} new — answer now</div>` : `<div class="group">Active orders</div>`}
      ${d.orders.length ? d.orders.map(card).join("") : `<div class="empty"><div class="bigic">${ic("orders")}</div>No active orders. New ones appear here.</div>`}`;
    const t = $("#tog"); bindSw(body);
    t.onclick = async () => { await api("/api/mg/shop/" + M.shop + "/toggle"); refresh(); };
    $("#busy").onclick = () => {
      const el = sheet(`<h3 style="margin:0 0 6px">🔥 Busy mode</h3><div class="sub">Add extra prep time to every order, or pause new orders.</div>
        <div class="seg">${[0, 10, 20].map((n) => `<button class="opt ${s.busy_extra === n ? "on" : ""}" data-x="${n}">${n ? "+" + n + " min" : "Off"}</button>`).join("")}</div>
        <div class="seg">${[[30, "⏸ 30 min"], [60, "⏸ 1 hour"], [0, "▶️ Resume"]].map((p) => `<button class="opt" data-p="${p[0]}">${p[1]}</button>`).join("")}</div>`);
      el.querySelectorAll("[data-x]").forEach((b) => b.onclick = async () => { await act("/api/mg/shop/" + M.shop + "/busy", { extra: +b.dataset.x }); closeSheet(); refresh(); });
      el.querySelectorAll("[data-p]").forEach((b) => b.onclick = async () => { await act("/api/mg/shop/" + M.shop + "/busy", { pause: +b.dataset.p }); closeSheet(); refresh(); });
    };
    body.querySelectorAll("[data-acc]").forEach((b) => b.onclick = () => {
      const el = sheet(`<h3 style="margin:0 0 6px">How long to prepare?</h3><div class="seg">${d.prep.map((m) => `<button class="opt" data-m="${m}">${m} min</button>`).join("")}</div>`);
      el.querySelectorAll("[data-m]").forEach((x) => x.onclick = async () => { await act("/api/mg/order/" + b.dataset.acc + "/act", { action: "accept", minutes: +x.dataset.m }, "Order accepted"); closeSheet(); refresh(); });
    });
    body.querySelectorAll("[data-rej]").forEach((b) => b.onclick = () => {
      const el = sheet(`<h3 style="margin:0 0 6px">Reject order</h3><div class="sub">The customer is refunded automatically.</div><div style="display:grid;gap:8px;margin-top:10px">${d.reject.map((r, i) => `<button class="opt" data-r="${i}">${h(r)}</button>`).join("")}</div>`);
      el.querySelectorAll("[data-r]").forEach((x) => x.onclick = async () => { await act("/api/mg/order/" + b.dataset.rej + "/act", { action: "reject", reason: +x.dataset.r }, "Order rejected"); closeSheet(); refresh(); });
    });
    body.querySelectorAll("[data-ready]").forEach((b) => b.onclick = async () => { await act("/api/mg/order/" + b.dataset.ready + "/act", { action: "ready" }, "Marked ready ✅"); refresh(); });
    const dot = $("#bd-orders"); if (dot && newN) dot.textContent = newN;
    every(10000, refresh);
  }

  // ---------------------------------------------------------------- shop: menu
  async function shopMenu(body) {
    const d = await api("/api/mg/shop/" + M.shop + "/menu");
    const secs = d.sections.concat(d.items.some((i) => !i.section_id) ? [{ id: 0, name: "Other" }] : []);
    const row = (i) => `<div class="mrow" data-i="${i.id}"><div class="th">${i.photo ? photo(i.photo) : "🍽"}</div>
      <div style="flex:1;min-width:0"><div class="gn" style="margin:0">${h(i.name)}</div><div><b>${money(i.price)}</b>${i.old_price > i.price ? `<span class="old">${money(i.old_price)}</span>` : ""}</div>
      <div class="sub">${i.left != null ? `${i.left} left · ` : ""}${i.fasting ? "🥣 " : ""}${i.available ? (i.sellable ? "On sale" : "⛔ " + h(({ sold_out: "Sold out", hours: "Outside item hours", unavailable: "Hidden" })[i.reason] || i.reason)) : "Hidden"}</div></div>${sw("av" + i.id, i.available)}</div>`;
    body.innerHTML = `<div style="display:flex;gap:8px;margin:12px 16px 0"><button class="btn" id="add">➕ Add item</button><button class="btn ghost" id="addsec" style="width:auto;padding:14px 16px">📂 Section</button></div>
      <div style="margin:8px 16px 0"><button class="chip" id="bulk">📋 Paste a whole menu</button></div>
      ${secs.map((s) => { const its = d.items.filter((i) => i.section_id === s.id); return its.length ? `<div class="group">${h(s.name)}</div><div class="card" style="padding:4px 14px">${its.map(row).join("")}</div>` : ""; }).join("") || `<div class="empty"><div class="bigic">${ic("orders")}</div>Your menu is empty. Add your first item.</div>`}`;
    bindSw(body);
    body.querySelectorAll(".mrow .sw").forEach((b) => b.onclick = async (e) => {
      e.stopPropagation(); const id = b.closest(".mrow").dataset.i; const on = b.dataset.on === "1" ? 0 : 1;
      b.dataset.on = on; b.classList.toggle("on", !!on); await act("/api/mg/item/" + id + "/update", { available: !!on }); refresh();
    });
    body.querySelectorAll(".mrow").forEach((r) => r.onclick = (e) => { if (e.target.closest(".sw")) return; editItem(d.items.find((i) => i.id === +r.dataset.i), d.sections); });
    $("#add").onclick = () => addItem(d.sections);
    $("#bulk").onclick = () => bulkSheet(d.sections);
    $("#addsec").onclick = () => {
      const el = sheet(`<h3 style="margin:0">New section</h3>${field("sn", "Name (e.g. Breakfast, Drinks)", "")}<button class="btn" id="ok" style="margin-top:14px">Save</button>`);
      el.querySelector("#ok").onclick = async () => { const j = await act("/api/mg/shop/" + M.shop + "/section", { name: val(el, "sn") }, "Section added"); if (j.code === "ok") { closeSheet(); refresh(); } };
    };
  }
  function bulkSheet(sections) {
    const el = sheet(`<h3 style="margin:0">📋 Paste a whole menu</h3><div class="sub" style="margin:6px 0">One item per line: name then price. A line ending with ":" starts a new section.<pre class="rep" style="margin:8px 0">Drinks:
Tea 20
Coffee 35 birr
Food:
Burger - 250</pre></div><textarea class="field" id="tx" rows="8" style="width:100%;margin-top:4px" placeholder="Burger 250"></textarea>
      ${sections.length ? `<label class="sub" style="display:block;margin-top:10px">Put items without a section in</label><select class="field" id="s" style="margin-top:4px"><option value="0">—</option>${sections.map((s) => `<option value="${s.id}">${h(s.name)}</option>`).join("")}</select>` : ""}
      <div id="pv" style="margin-top:10px"></div><button class="btn" id="ok" style="margin-top:14px">Check</button>`);
    const call = (commit) => api("/api/mg/shop/" + M.shop + "/items/bulk", { text: el.querySelector("#tx").value, section_id: el.querySelector("#s") ? +val(el, "s") : 0, commit });
    let checked = null;
    el.querySelector("#tx").oninput = () => { checked = null; el.querySelector("#ok").textContent = "Check"; };
    el.querySelector("#ok").onclick = async () => {
      const txt = el.querySelector("#tx").value, b = el.querySelector("#ok");
      if (checked === txt) { b.disabled = true; const j = await call(true); b.disabled = false; if (j.code === "ok") { closeSheet(); toast(j.added + " items added ✅"); refresh(); } else toast("Nothing to add"); return; }
      const j = await call(false); checked = txt;
      el.querySelector("#pv").innerHTML = (j.rows.length ? `<div class="card" style="margin:0;padding:8px 14px">${j.rows.map((r) => `<div class="mrow"><div style="flex:1;min-width:0">${h(r.name)}${r.section ? `<div class="sub">${h(r.section)}</div>` : ""}</div><b>${money(r.price)}</b></div>`).join("")}</div>` : "") +
        (j.errors.length ? `<div class="sub" style="margin-top:8px;color:var(--bad)">Skipped:<br>${j.errors.map((e) => `line ${e.line}: ${h(e.text)} (${h(e.why)})`).join("<br>")}</div>` : "");
      if (j.rows.length) b.textContent = "Add " + j.rows.length + " items"; else toast("Nothing found. Use: name then price.");
    };
  }
  function addItem(sections) {
    const el = sheet(`<h3 style="margin:0">Add item</h3>${field("n", "Name", "")}${field("p", "Price (birr)", "", "number")}${field("d", "Description (optional)", "")}
      ${sections.length ? `<label class="sub" style="display:block;margin-top:10px">Section</label><select class="field" id="s" style="margin-top:4px"><option value="0">—</option>${sections.map((s) => `<option value="${s.id}">${h(s.name)}</option>`).join("")}</select>` : ""}
      <button class="btn" id="ok" style="margin-top:14px">Add item</button><div class="sub" style="margin-top:8px">You can add a photo, stock and sale price right after.</div>`);
    el.querySelector("#ok").onclick = async () => {
      const j = await act("/api/mg/shop/" + M.shop + "/item/new", { name: val(el, "n"), price: num(el, "p"), desc: val(el, "d"), section_id: el.querySelector("#s") ? +val(el, "s") : 0 }, "Item added");
      if (j.code === "ok") { closeSheet(); const m = await api("/api/mg/shop/" + M.shop + "/menu"); await refresh(); editItem(j.item, m.sections); }
    };
  }
  function editItem(i, sections) {
    const el = sheet(`<div style="display:flex;gap:12px;align-items:center"><div class="th lg" id="ph">${i.photo ? photo(i.photo) : "🍽"}</div><div style="flex:1"><button class="chip" id="pick">📷 ${i.photo ? "Change" : "Add"} photo</button></div></div>
      ${field("n", "Name", i.name)}${field("p", "Price (birr)", i.price, "number")}${field("o", "Old price — shown crossed out (0 = no sale)", i.old_price, "number")}${field("d", "Description", i.desc)}
      <label class="sub" style="display:block;margin-top:10px">Stock</label>
      <div class="seg" id="mode">${[["none", "Unlimited"], ["count", "Fixed units"], ["daily", "Daily limit"]].map((m) => `<button class="opt ${i.mode === m[0] ? "on" : ""}" data-m="${m[0]}">${m[1]}</button>`).join("")}</div>
      <div id="stockwrap" ${i.mode === "none" ? 'style="display:none"' : ""}>${field("st", i.mode === "daily" ? "Units per day" : "Units in stock now", i.mode === "daily" ? i.daily : i.qty, "number")}</div>
      <div style="display:flex;justify-content:space-between;align-items:center;margin-top:14px"><span>🥣 Fasting food</span>${sw("fs", i.fasting)}</div>
      <div style="display:flex;gap:8px;margin-top:14px"><button class="btn" id="ok">Save</button><button class="btn ghost" id="cpy" style="width:auto;padding:14px 16px">⧉ Copy</button><button class="btn ghost" id="del" style="width:auto;padding:14px 16px;color:var(--bad)">🗑</button></div>`);
    bindSw(el); let mode = i.mode;
    el.querySelectorAll("#mode .opt").forEach((b) => b.onclick = () => { mode = b.dataset.m; el.querySelectorAll("#mode .opt").forEach((x) => x.classList.toggle("on", x === b)); el.querySelector("#stockwrap").style.display = mode === "none" ? "none" : ""; });
    el.querySelector("#pick").onclick = () => pickPhoto("/api/mg/item/" + i.id + "/photo", (j) => { i.photo = j.item.photo; el.querySelector("#ph").innerHTML = photo(j.item.photo); refresh(); });
    el.querySelector("#ok").onclick = async () => {
      const data = { name: val(el, "n"), price: num(el, "p"), old_price: num(el, "o") || 0, desc: val(el, "d"), fasting: el.querySelector("#fs").dataset.on === "1", mode };
      if (mode !== "none") data.stock = num(el, "st") || 0;
      const j = await act("/api/mg/item/" + i.id + "/update", data, "Saved ✅"); if (j.code === "ok") { closeSheet(); refresh(); }
    };
    el.querySelector("#cpy").onclick = async () => {
      const j = await act("/api/mg/item/" + i.id + "/copy", {}, "Copied ✅"); if (j.code !== "ok") return;
      closeSheet(); const m = await api("/api/mg/shop/" + M.shop + "/menu"); await refresh(); editItem(j.item, m.sections);
    };
    el.querySelector("#del").onclick = () => {
      const c = sheet(`<h3 style="margin:0 0 6px">Delete ${h(i.name)}?</h3><div class="sub">It disappears from the menu and customers' carts.</div><div style="display:flex;gap:8px;margin-top:14px"><button class="btn ghost" id="no">Keep</button><button class="btn" id="yes" style="background:var(--bad)">Delete</button></div>`);
      c.querySelector("#no").onclick = closeSheet;
      c.querySelector("#yes").onclick = async () => { await act("/api/mg/item/" + i.id + "/delete", {}, "Deleted"); closeSheet(); refresh(); };
    };
  }

  // ---------------------------------------------------------------- shop: settings + report
  async function insightsSheet(days) {
    const d = await api("/api/mg/shop/" + M.shop + "/insights", { days });
    if (d.error) { toast("Not allowed"); return; }
    const mx = Math.max(1, ...d.hours), hr = (i) => (i % 12 || 12) + (i < 12 ? "am" : "pm");
    const el = sheet(`<h3 style="margin:0">📈 Insights</h3><div class="seg" style="margin:8px 0">${[7, 30].map((x) => `<button class="opt ${x === d.days ? "on" : ""}" data-x="${x}">${x} days</button>`).join("")}</div>
      <div class="stats"><div><b>${d.sales}</b><span>birr sold</span></div><div><b>${d.orders}</b><span>orders</span></div><div><b>${d.avg}</b><span>avg order</span></div></div>
      <div class="sub" style="margin:8px 0">After commission: <b>${d.net} birr</b> · cancelled: ${d.cancelled}${d.rating ? " · ⭐ " + d.rating + " (" + d.rating_count + ")" : ""}<br>${d.customers} customers, ${d.repeat} came back more than once</div>
      ${d.orders ? `<div class="group" style="margin:12px 0 4px">Busy hours${d.peak !== null ? " · peak " + hr(d.peak) : ""}</div><div style="display:flex;align-items:flex-end;gap:2px;height:70px">${d.hours.map((n, i) => `<div title="${hr(i)}: ${n}" style="flex:1;height:${Math.max(3, Math.round(n / mx * 100))}%;background:${n === mx ? "var(--accent)" : "var(--line)"};border-radius:3px"></div>`).join("")}</div><div class="sub" style="display:flex;justify-content:space-between"><span>12am</span><span>6am</span><span>12pm</span><span>6pm</span><span>11pm</span></div>
      <div class="group" style="margin:12px 0 4px">Best sellers</div><div class="card" style="padding:2px 14px;margin:0">${d.top.map((t, i) => `<div class="mrow"><div style="flex:1;min-width:0">${i + 1}. ${h(t.name)}</div><span class="sub">${t.qty}× · ${t.sales} birr</span></div>`).join("")}</div>
      <div class="group" style="margin:12px 0 4px">Day by day</div><div class="card" style="padding:2px 14px;margin:0">${d.daily.map((x) => `<div class="mrow"><div style="flex:1">${h(x.date)}<div class="sub">${x.n} orders</div></div><b>${x.sales}</b></div>`).join("")}</div>` : `<div class="sub" style="padding:14px 0">No delivered orders in this period yet.</div>`}`);
    el.querySelectorAll("[data-x]").forEach((b) => b.onclick = () => { closeSheet(); insightsSheet(+b.dataset.x); });
  }
  async function shopSettings(body) {
    const d = await api("/api/mg/shop/" + M.shop + "/settings"), s = d.settings;
    const rep = await api("/api/mg/shop/" + M.shop + "/report", { days: M.days || 1 });
    body.innerHTML = `<div class="card"><b>📊 Sales report</b><div class="seg">${[[1, "Today"], [7, "7 days"], [30, "30 days"]].map((x) => `<button class="opt ${(M.days || 1) === x[0] ? "on" : ""}" data-d="${x[0]}">${x[1]}</button>`).join("")}</div>
        <pre class="rep">${h(rep.text)}</pre><button class="chip" id="ins" style="margin-top:8px">📈 Best sellers & busy hours</button></div>
      <div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><b>🏷 Promo codes</b><button class="chip on" id="pm">Manage</button></div><div class="sub" style="margin-top:6px">Give customers a discount code for your shop. You pay for the discount.</div></div>
      <div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><b>👥 Staff</b><button class="chip on" id="stf">Manage</button></div><div class="sub" style="margin-top:6px">Invite people who help you run orders and the menu.</div></div>
      <div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><b>⭐ Reviews</b><button class="chip on" id="rvw">See</button></div><div class="sub" style="margin-top:6px">What customers say about your shop.</div></div>
      <div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><b>🔔 New-order alerts</b><button class="chip on" id="alv">Change</button></div><div class="sub" style="margin-top:6px">How strongly we remind you until you accept an order.</div></div>
      <div class="card"><b>⚙️ Shop settings</b>
        <div style="margin-top:10px"><button class="chip" id="logo">🖼 Change logo</button> <button class="chip" id="loc">📍 ${s.location ? "Update" : "Set"} location</button></div>
        ${field("n", "Shop name", s.name)}${field("d", "Description", s.description)}${field("ph", "Phone", s.phone, "tel")}
        <div style="display:flex;gap:10px"><div style="flex:1">${field("ot", "Opens", s.open_time, "time")}</div><div style="flex:1">${field("ct", "Closes", s.close_time, "time")}</div></div>
        ${field("mo", "Minimum order (birr)", s.min_order, "number")}${field("dl", "Daily order limit (0 = none)", s.daily_limit, "number")}${field("po", "Payout info (Telebirr / bank)", s.payout_info)}
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:14px"><span>💳 Custom orders with deposit</span>${sw("dp", s.deposit)}</div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:10px"><span>🗓 Scheduled orders</span>${sw("sc", s.sched)}</div>
        <button class="btn" id="save" style="margin-top:16px">Save settings</button></div>`;
    bindSw(body);
    body.querySelectorAll("[data-d]").forEach((b) => b.onclick = () => { M.days = +b.dataset.d; refresh(); });
    body.querySelector("#ins").onclick = () => insightsSheet(M.days === 30 ? 30 : 7);
    $("#pm").onclick = () => promoSheet(M.shop);
    $("#rvw").onclick = () => reviewsPanel(M.shop);
    $("#stf").onclick = () => staffSheet(M.shop);
    $("#alv").onclick = () => shopAlertSheet(M.shop);
    $("#logo").onclick = () => pickPhoto("/api/mg/shop/" + M.shop + "/logo", () => refresh());
    $("#loc").onclick = async () => {
      toast("Getting location…");
      try { const p = await getLocation(); const j = await act("/api/mg/shop/" + M.shop + "/settings/save", { lat: p.latitude, lng: p.longitude }, "Location saved 📍"); if (j.code === "ok") refresh(); }
      catch (e) { toast("Could not get location. Allow location access."); }
    };
    $("#save").onclick = async () => {
      const j = await act("/api/mg/shop/" + M.shop + "/settings/save", { name: val(body, "n"), description: val(body, "d"), phone: val(body, "ph"), open_time: val(body, "ot"), close_time: val(body, "ct"),
        min_order: num(body, "mo") || 0, daily_limit: num(body, "dl") || 0, payout_info: val(body, "po"), deposit: $("#dp").dataset.on === "1", sched: $("#sc").dataset.on === "1" }, "Saved ✅");
      if (j.code === "ok") { M.me = null; await loadMe(); refresh(); }
    };
  }

  // ---------------------------------------------------------------- admin
  async function adHome(body) {
    const [d, ctl] = await Promise.all([api("/api/ad/dashboard"), api("/api/ad/control")]), t = d.todo;
    const names = { awaiting_payment: "Awaiting payment", payment_review: "Payment review", awaiting_shop: "Awaiting shop", preparing: "Preparing", awaiting_balance: "Awaiting balance", ready: "Ready", picked_up: "On the way" };
    const active = Object.values(d.stages).reduce((a, b) => a + b, 0);
    const tile = (ico, n, label) => `<div><div style="color:var(--accent);display:flex;justify-content:center;margin-bottom:4px">${ic(ico, "sm")}</div><b>${n}</b><span>${label}</span></div>`;
    const todo = [["pays", "card", "Payments to review", t.payments], ["shops", "store", "Shop applications", t.shops], ["riders", "bike", "Rider applications", t.riders], ["tix", "ticket", "Open tickets", t.tickets]];
    const L = ctl.live, ctlHtml = `<div class="card" style="display:flex;align-items:center;gap:12px;${ctl.maintenance ? "border:1px solid var(--bad)" : ""}"><div style="flex:1"><b>${ctl.maintenance ? "⏸ Ordering is PAUSED" : "Ordering is on"}</b><div class="sub">${ctl.maintenance ? "Customers cannot place new orders." : "Pause all new orders in an emergency."}</div></div>${sw("mt", ctl.maintenance)}</div>
      ${ctl.errors ? `<div class="card" id="errs" style="border:1px solid var(--bad);cursor:pointer">⚠️ <b>${ctl.errors} error${ctl.errors === 1 ? "" : "s"} in the last 24 hours</b><div class="sub">Tap to see what failed</div></div>` : ""}
      <div class="card" id="srch" style="display:flex;gap:10px;align-items:center;cursor:pointer"><span style="color:var(--accent)">${ic("search", "sm")}</span><div class="sub" style="flex:1">Find an order by code, phone, customer or shop</div></div>
      <div class="group">Control room</div><div class="card"><div class="stats" style="margin-top:0">${tile("orders", L.active_orders, "active orders")}${tile("clock", L.orders_hour, "new in 1 hr")}${tile("bike", L.riders_online, L.riders_busy + " busy · online")}</div>
        <div class="sub" style="margin-top:10px">🏪 ${L.shops_open} of ${L.shops_total} shops open · ✅ ${L.delivered_today} delivered · ❌ ${L.cancelled_today} cancelled today · 👤 ${L.new_users_today} new customers</div></div>
      ${ctl.stuck.length ? `<div class="group" style="color:var(--bad)">Stuck orders · ${ctl.stuck.length}</div><div class="card" style="padding:4px 14px">${ctl.stuck.map((x) => `<div class="mrow" data-so="${x.id}"><div style="flex:1;min-width:0"><b>#${h(x.code)}</b> · ${h(x.shop)}<div class="sub" style="color:var(--bad)">${h(x.why)} · ${x.mins} min</div></div><span class="sub">${ic("chev", "xs")}</span></div>`).join("")}</div>` : `<div class="card"><div class="sub">${ic("check", "xs")} Nothing is stuck. All orders are moving.</div></div>`}`;
    body.innerHTML = ctlHtml + `<div class="group">Today</div><div class="card"><div class="stats" style="margin-top:0">${tile("check", d.today.delivered, "delivered")}${tile("cash", d.today.sales, "sales (birr)")}${tile("chart", d.today.commission, "commission")}</div></div>
      <div class="group">Needs your attention</div><div class="card" style="padding-top:4px;padding-bottom:4px">${todo.map((x) => `<div class="mi" data-go="${x[0]}"><div class="ib">${ic(x[1], "sm")}</div><div style="flex:1;font-weight:650">${x[2]}</div>${x[3] ? `<span class="mnote">${x[3]}</span>` : `<span class="sub">${ic("check", "sm")}</span>`}<span class="go">${ic("chev", "sm")}</span></div>`).join("")}
        ${t.flags ? `<div class="sub" style="padding:8px 0 4px">${ic("flag", "xs")} ${t.flags} flag(s) — handled in the bot chat</div>` : ""}</div>
      <div class="group">Live orders · ${active}</div><div class="card">${Object.keys(d.stages).map((k) => `<div class="mrow"><div style="flex:1">${names[k] || k}</div><span class="st">${d.stages[k]}</span></div>`).join("") || `<div class="sub">Nothing in progress.</div>`}
        <div class="sub" style="margin-top:10px">${ic("bike", "xs")} Riders online: <b>${d.riders.online}</b> of ${d.riders.total}</div></div>`;
    bindSw(body); const mt = body.querySelector("#mt"); if (mt) mt.addEventListener("click", async () => { const on = mt.dataset.on === "1"; const j = await act("/api/ad/maintenance", { on }, on ? "Ordering paused ⏸" : "Ordering resumed ✅"); if (j.code === "ok") refresh(); });
    body.querySelector("#srch").onclick = orderSearchSheet;
    const er = body.querySelector("#errs"); if (er) er.onclick = () => auditSheet("error", 0);
    body.querySelectorAll("[data-so]").forEach((r) => r.onclick = () => adOrderSheet(+r.dataset.so));
    body.querySelectorAll("[data-go]").forEach((r) => r.onclick = () => { M.from = ADMORE.includes(r.dataset.go) ? "home" : null; M.adtab = r.dataset.go; render(); });
    ["pays:payments", "shops:shops"].forEach((x) => { const [k, f] = x.split(":"); const e = $("#bd-" + k); if (e && t[f]) e.textContent = t[f]; });
    const bm = $("#bd-more"); if (bm && (t.riders || t.tickets)) bm.textContent = (t.riders || 0) + (t.tickets || 0);
    every(15000, refresh);
  }
  async function adPays(body) {
    const d = await api("/api/ad/payments");
    body.innerHTML = d.payments.length ? d.payments.map((p) => `<div class="card"><div style="display:flex;justify-content:space-between"><b>#${h(p.code)} · ${p.amount} birr</b><span class="sub">${p.age} min ago</span></div>
      <div class="sub">${h(p.customer)} → ${h(p.shop)}${p.kind === "balance" ? " · balance payment" : ""}</div>
      ${p.photo ? `<img class="shot" src="${h(p.photo)}" data-zoom="${h(p.photo)}" alt="payment screenshot">` : ""}${p.ref ? `<div class="card" style="margin:8px 0 0;background:var(--bg)"><div class="sub">Receipt ID — check it in Telebirr / CBE:</div><b style="font-size:17px;user-select:all">${h(p.ref)}</b>${p.note ? `<div class="sub">${h(p.note)}</div>` : ""}</div>` : ""}
      <div style="display:flex;gap:8px;margin-top:10px"><button class="btn" data-ok="${p.id}">✅ Approve</button><button class="btn ghost" data-no="${p.id}">✖ Reject</button></div></div>`).join("")
      : `<div class="empty"><div class="bigic">${ic("check")}</div>No payments waiting.</div>`;
    body.querySelectorAll("[data-zoom]").forEach((i) => i.onclick = () => { const el = sheet(`<img src="${h(i.dataset.zoom)}" style="width:100%;border-radius:var(--r-s)">`); });
    body.querySelectorAll("[data-ok]").forEach((b) => b.onclick = async () => { b.disabled = true; await act("/api/ad/payment/" + b.dataset.ok + "/approve", {}, "Payment approved ✅"); refresh(); });
    body.querySelectorAll("[data-no]").forEach((b) => b.onclick = () => {
      const el = sheet(`<h3 style="margin:0 0 6px">Reject — reason</h3><div style="display:grid;gap:8px;margin-top:10px">${d.reasons.map((r, i) => `<button class="opt" data-r="${i}">${h(r)}</button>`).join("")}</div>`);
      el.querySelectorAll("[data-r]").forEach((x) => x.onclick = async () => { await act("/api/ad/payment/" + b.dataset.no + "/reject", { reason: +x.dataset.r }, "Rejected, customer notified"); closeSheet(); refresh(); });
    });
    every(10000, refresh);
  }
  async function adOrders(body) {
    const scope = M.oscope || "active", d = await api("/api/ad/orders", { scope });
    body.innerHTML = `<div class="seg" style="margin:10px 16px 0"><button class="opt ${scope === "active" ? "on" : ""}" data-sc="active">Active</button><button class="opt ${scope === "recent" ? "on" : ""}" data-sc="recent">Recent</button></div>
      <div class="card" style="padding:4px 14px">${d.orders.map((o) => `<div class="mrow" data-o="${o.id}"><div style="flex:1;min-width:0"><b>${ST[o.status] || "•"} #${h(o.code)}</b> · ${h(o.shop)}<div class="sub">${h(o.label)} · ${o.total} birr · ${o.age} min${!o.rider && ["preparing", "ready"].includes(o.status) ? " · ⚠ no rider" : ""}</div></div><span class="sub">›</span></div>`).join("") || `<div class="empty">No orders.</div>`}</div>`;
    body.querySelectorAll("[data-sc]").forEach((b) => b.onclick = () => { M.oscope = b.dataset.sc; refresh(); });
    body.querySelectorAll("[data-o]").forEach((r) => r.onclick = () => adOrderSheet(+r.dataset.o));
    every(15000, refresh);
  }
  async function adOrderSheet(id) {
    const d = await api("/api/ad/order/" + id), o = d.order;
    const el = sheet(`<h3 style="margin:0">#${h(o.code)} · ${h(o.shop)}</h3><div class="sub">${h(o.label)} · created ${h(o.created)}</div>
      <div style="margin:10px 0">${o.items.map((i) => `<div><b>${i.qty}×</b> ${h(i.name)}</div>`).join("")}</div>
      <div class="sub">👤 ${h(o.customer)} ${h(o.phone)} · 📍 ${o.km} km<br>Items ${o.subtotal} · Delivery ${o.delivery} · Discount ${o.discount} · Tip ${o.tip}<br><b>Total ${o.total}</b> · Paid ${o.paid}${o.rider ? `<br>🛵 ${h(o.rider)} ${h(o.rider_phone)}` : ""}${o.cancel_reason ? `<br>Cancelled: ${h(o.cancel_reason)}` : ""}</div>
      ${d.riders.length ? `<label class="sub" style="display:block;margin-top:12px">Assign rider</label><div class="seg">${d.riders.map((r) => `<button class="opt" data-r="${r.id}">${r.online ? "🟢" : "⚪"} ${h(r.name)} (${r.active})</button>`).join("")}</div>` : ""}
      <button class="btn ghost" id="tl" style="margin-top:14px">🛠 Admin tools & history</button>
      ${o.can_cancel ? `<button class="btn ghost" id="cn" style="margin-top:10px;color:var(--bad)">🚫 Cancel + refund</button>` : ""}`);
    el.querySelector("#tl").onclick = () => orderToolsSheet(id, o);
    el.querySelectorAll("[data-r]").forEach((b) => b.onclick = async () => { const j = await act("/api/ad/order/" + id + "/assign", { rider: +b.dataset.r }, "Rider assigned ✅"); if (j.code === "ok") { closeSheet(); refresh(); } });
    const cn = el.querySelector("#cn"); if (cn) cn.onclick = () => { if (cn.dataset.sure) { act("/api/ad/order/" + id + "/cancel", {}, "Order cancelled").then(() => { closeSheet(); refresh(); }); } else { cn.dataset.sure = 1; cn.textContent = "Tap again to confirm cancel + refund"; } };
  }
  async function adShops(body) {
    const d = await api("/api/ad/shops");
    body.innerHTML = (await appBar("shop")) + d.shops.map((s) => `<div class="card"><div style="display:flex;gap:12px;align-items:center"><div class="th">${s.photo ? photo(s.photo) : "🏪"}</div><div style="flex:1;min-width:0"><b>${h(s.name)}</b> ${s.featured ? "🌟" : ""}<div class="sub">${h(s.phone)} · ★ ${s.rating} · owed ${s.owed}${s.waiting ? " · ⏳ waiting list" : ""}${s.info_req ? " · ℹ️ info asked" : ""}</div></div><span class="pill ${s.status === "active" ? "open" : s.status === "pending" ? "warn" : "shut"}">${h(s.status)}</span></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
      ${s.status === "pending" ? `<button class="chip on" data-a="approve:${s.id}">✅ Approve</button><button class="chip" data-a="reject:${s.id}">✖ Reject</button>` : ""}
      ${s.status === "active" ? `<button class="chip" data-a="suspend:${s.id}">⛔ Suspend</button>` : ""}${["suspended", "rejected"].includes(s.status) ? `<button class="chip on" data-a="approve:${s.id}">✅ Activate</button>` : ""}
      <button class="chip" data-a="feature:${s.id}">🌟 ${s.featured ? "Unfeature" : "Feature"}</button><button class="chip" data-a="day:${s.id}">${s.is_day ? "✔ Shop of the day" : "Shop of the day"}</button><button class="chip" data-cm="${s.id}:${s.commission}">💯 ${s.commission}%</button><button class="chip" data-open="${s.id}">🏪 Open panel</button><button class="chip" data-rv="shop:${s.id}">📋 Review</button>${M.me.support ? "" : `<button class="chip" style="color:var(--bad)" data-del="${s.id}:${h(s.name).replace(/:/g, "&#58;")}">🗑 Delete</button>`}</div></div>`).join("") || `<div class="empty">No shops.</div>`;
    body.querySelectorAll("[data-a]").forEach((b) => b.onclick = async () => { const [a, id] = b.dataset.a.split(":"); await act(`/api/ad/shop/${id}/${a}`, {}, "Done ✅"); refresh(); });
    body.querySelectorAll("[data-open]").forEach((b) => b.onclick = () => { M.ret = { mode: "admin", adtab: "shops", shop: M.shop, tab: M.tab }; M.mode = "shop"; M.shop = +b.dataset.open; M.tab = "orders"; if (!M.me.shops.some((s) => s.id === M.shop)) M.me.shops.push({ id: M.shop, name: "Shop #" + M.shop, role: "admin", status: "active" }); refresh(); });
    bindAppBar(body, "shop"); body.querySelectorAll("[data-rv]").forEach((b) => b.onclick = () => reviewSheet(...b.dataset.rv.split(":")));
    body.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => dangerSheet("shop", +b.dataset.del.split(":")[0], b.dataset.del.slice(b.dataset.del.indexOf(":") + 1)));
    body.querySelectorAll("[data-cm]").forEach((b) => b.onclick = () => {
      const [id, cm] = b.dataset.cm.split(":"); const el = sheet(`<h3 style="margin:0">Commission %</h3>${field("c", "Percent taken from this shop's sales (0–50)", cm, "number")}<button class="btn" id="ok" style="margin-top:14px">Save</button>`);
      el.querySelector("#ok").onclick = async () => { const j = await act(`/api/ad/shop/${id}/commission`, { pct: val(el, "c") }, "Saved ✅"); if (j.code === "ok") { closeSheet(); refresh(); } };
    });
  }
  async function adRiders(body) {
    const d = await api("/api/ad/riders");
    body.innerHTML = (await appBar("rider")) + d.riders.map((r) => `<div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><div><b>${r.online ? "🟢" : "⚪"} ${h(r.name)}</b><div class="sub">${h(r.phone)} · ${h(r.vehicle)} · ${r.active} active · owed ${r.owed}${r.waiting ? " · ⏳ waiting list" : ""}${r.info_req ? " · ℹ️ info asked" : ""}</div></div><span class="pill ${r.status === "active" ? "open" : r.status === "pending" ? "warn" : "shut"}">${h(r.status)}</span></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px"><button class="chip" data-rv="rider:${r.id}">📋 Review</button>${r.status === "pending" ? `<button class="chip on" data-a="approve:${r.id}">✅ Approve</button><button class="chip" data-a="reject:${r.id}">✖ Reject</button>` : ""}${r.status === "active" ? `<button class="chip" data-a="suspend:${r.id}">⛔ Suspend</button>` : ""}${["suspended", "rejected"].includes(r.status) ? `<button class="chip on" data-a="approve:${r.id}">✅ Activate</button>` : ""}${M.me.support ? "" : `<button class="chip" style="color:var(--bad)" data-rm="${r.id}" data-nm="${h(r.name)}">🗑 Remove</button>`}</div></div>`).join("") || `<div class="empty">No riders yet.</div>`;
    body.querySelectorAll("[data-a]").forEach((b) => b.onclick = async () => { const [a, id] = b.dataset.a.split(":"); await act(`/api/ad/rider/${id}/${a}`, {}, "Done ✅"); refresh(); });
    bindAppBar(body, "rider"); body.querySelectorAll("[data-rv]").forEach((b) => b.onclick = () => reviewSheet(...b.dataset.rv.split(":")));
    body.querySelectorAll("[data-rm]").forEach((b) => b.onclick = () => dangerSheet("rider", +b.dataset.rm, b.dataset.nm));
  }
  // Applications: accepting switch, cap, waiting list, review sheet with private documents
  async function appBar(kind) {
    if (M.me.support) return "";
    let a; try { a = (await api("/api/ad/applications"))[kind]; } catch (e) { return ""; }
    const label = kind === "shop" ? "shops" : "riders";
    return `<div class="card" id="appbar"><div class="row" style="align-items:center;padding:0"><div style="flex:1;min-width:0"><b>📥 Accepting new ${label}</b><div class="sub">${a.accepting ? "Open for applications" : a.switch ? "Cap reached: new applicants wait" : "Closed: new applicants join the waiting list"} · ${a.active} active${a.cap ? " / cap " + a.cap : ""}</div></div><button class="sw ${a.switch ? "on" : ""}" id="acc" aria-label="Accepting"><i></i></button></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px"><button class="chip" id="cap">🔢 Limit: ${a.cap || "none"}</button><button class="chip ${a.waiting ? "on" : ""}" id="wl">⏳ Waiting list: ${a.waiting}</button>${a.review ? `<span class="pill warn">${a.review} to review</span>` : ""}</div></div>`;
  }
  function bindAppBar(body, kind) {
    const acc = body.querySelector("#acc"); if (!acc) return;
    acc.onclick = async () => { await act("/api/ad/applications/set", { kind, accepting: !acc.classList.contains("on") }, "Saved ✅"); refresh(); };
    body.querySelector("#cap").onclick = () => {
      const el = sheet(`<h3 style="margin:0">Limit active ${kind}s</h3><div class="sub">New applicants join the waiting list once this many are active. 0 = no limit.</div>${field("c", "Maximum active", "", "number")}<button class="btn" id="ok" style="margin-top:14px">Save</button>`);
      el.querySelector("#ok").onclick = async () => { const j = await act("/api/ad/applications/set", { kind, cap: val(el, "c") || 0 }, "Saved ✅"); if (j.code === "ok") { closeSheet(); refresh(); } };
    };
    body.querySelector("#wl").onclick = () => {
      const el = sheet(`<h3 style="margin:0">⏳ Waiting list</h3><div class="sub">Move the first applicants (oldest first) into review. They get a message and you get the usual approval alert.</div>${field("n", "How many to take in", "1", "number")}<button class="btn" id="ok" style="margin-top:14px">Take them in</button>`);
      el.querySelector("#ok").onclick = async () => { const j = await act("/api/ad/applications/promote", { kind, n: val(el, "n") }, ""); if (j.code === "ok") { closeSheet(); toast(j.moved + " moved to review ✅"); refresh(); } };
    };
  }
  async function reviewSheet(kind, id) {
    const d = await api(`/api/ad/application/${kind}/${id}`);
    if (d.code === "gone") { toast("Not found"); return; }
    const el = sheet(`<h3 style="margin:0">📋 ${h(d.name)}</h3><div class="sub">${kind} · ${h(d.status)}${d.waiting ? " · ⏳ waiting #" + d.position : ""} · applied ${h(d.applied)}</div>
      <div class="card" style="margin:10px 0"><div class="mrow"><div class="sub" style="width:110px">Phone</div><b>${h(d.phone)}</b></div><div class="mrow"><div class="sub" style="width:110px">Telegram</div><b>${h(d.telegram)}</b></div>
      ${d.rows.map((r) => `<div class="mrow"><div class="sub" style="width:110px">${h(r.k)}</div><div style="flex:1;min-width:0;word-break:break-word">${/^https:\/\//.test(r.v) ? `<a href="${h(r.v)}" target="_blank">Open map</a>` : h(r.v)}</div></div>`).join("")}
      ${d.payout ? `<div class="mrow"><div class="sub" style="width:110px">Payout</div><b>${h(d.payout)}</b></div>` : ""}</div>
      ${d.info_req ? `<div class="card" style="margin:10px 0">ℹ️ You asked: ${h(d.info_req)}</div>` : ""}${d.note ? `<div class="card" style="margin:10px 0">Reject reason: ${h(d.note)}</div>` : ""}
      <label class="sub">Documents (private)</label><div style="display:grid;gap:8px;margin:6px 0">${d.docs.map((x) => `<button class="chip ${x.have ? "on" : ""}" ${x.have ? `data-doc="${x.field}"` : "disabled"}>${h(x.label)} ${x.have ? "· view" : "· missing"}</button>`).join("")}</div><div id="img"></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">${d.status !== "active" ? `<button class="btn" id="ap" style="flex:1">✅ Approve</button>` : ""}${d.status === "pending" ? `<button class="btn ghost" id="inf">ℹ️ Ask for info</button><button class="btn ghost" id="wt">${d.waiting ? "▶ Take off waiting list" : "⏳ Put on waiting list"}</button>` : ""}${d.status !== "rejected" && d.status !== "active" ? `<button class="btn ghost" id="rj" style="color:var(--bad)">✖ Reject with reason</button>` : ""}</div>`);
    el.querySelectorAll("[data-doc]").forEach((b) => b.onclick = async () => {
      b.disabled = true;
      try {
        const r = await fetch(`/api/ad/doc/${kind}/${id}/${b.dataset.doc}`, { method: "POST", headers: { "X-Init-Data": initData() } });
        if (!r.ok) throw 0; const u = URL.createObjectURL(await r.blob());
        el.querySelector("#img").innerHTML = `<img src="${u}" style="width:100%;border-radius:var(--r-s);margin-top:6px" alt="">`;
      } catch (e) { toast("Could not load the photo"); }
      b.disabled = false;
    });
    const path = (a) => `/api/ad/${kind}/${id}/${a}`;
    const ap = el.querySelector("#ap"); if (ap) ap.onclick = async () => { const j = await act(path("approve"), {}, "Approved ✅"); closeSheet(); refresh(); };
    const ask = (title, ph, call) => { const e2 = sheet(`<h3 style="margin:0">${title}</h3>${field("m", ph, "")}<button class="btn" id="ok" style="margin-top:14px">Send</button>`); e2.querySelector("#ok").onclick = async () => { const j = await act(`/api/ad/application/${kind}/${id}/${call}`, { message: val(e2, "m") }, "Sent ✅"); if (j.code === "ok") { closeSheet(); refresh(); } }; };
    const inf = el.querySelector("#inf"); if (inf) inf.onclick = () => ask("Ask for more information", "What do you need? (the applicant sees this)", "info");
    const rj = el.querySelector("#rj"); if (rj) rj.onclick = () => ask("Reject with reason", "Reason (the applicant sees this)", "reject");
    const wt = el.querySelector("#wt"); if (wt) wt.onclick = async () => { await act(`/api/ad/application/${kind}/${id}/waitlist`, { on: !d.waiting }, "Saved ✅"); closeSheet(); refresh(); };
  }
  // Type-the-name confirmation for deleting a shop / removing a rider
  function dangerSheet(kind, id, name) {
    const shop = kind === "shop";
    const el = sheet(`<h3 style="margin:0;color:var(--bad)">${shop ? "🗑 Delete shop" : "🗑 Remove rider"}</h3>
      <p class="sub" style="margin:8px 0">${shop ? "The shop disappears from the app, its menu and staff are removed, and the owner can apply again. Shops with past orders are archived so old receipts stay correct." : "The rider loses access and can apply again as a new rider."} This cannot be undone.</p>
      <p style="margin:8px 0">Type <b>${h(name)}</b> to confirm:</p>${field("cf", "", "", "text")}<button class="btn" id="ok" disabled style="margin-top:14px;background:var(--bad)">${shop ? "Delete shop" : "Remove rider"}</button>`);
    const inp = el.querySelector("#cf"), ok = el.querySelector("#ok");
    const norm = (x) => x.trim().replace(/\s+/g, " ").toLowerCase();
    inp.oninput = () => { ok.disabled = norm(inp.value) !== norm(name); };
    ok.onclick = async () => {
      ok.disabled = true;
      const j = await api(`/api/ad/${kind}/${id}/${shop ? "delete" : "remove"}`, { confirm: inp.value });
      if (j.code === "ok") { closeSheet(); toast(shop ? (j.archived ? "Shop removed (archived) ✅" : "Shop deleted ✅") : "Rider removed ✅"); refresh(); return; }
      ok.disabled = false;
      toast(j.code === "active_orders" ? `Blocked: ${j.n} active order(s). Finish or cancel them first.` : j.code === "owed" ? `Blocked: unpaid balance of ${j.amount} birr. Settle it first.` : j.code === "confirm" ? "Name does not match." : "Could not do that.");
    };
  }


  // ---------------------------------------------------------------- admin power tools
  function orderSearchSheet() {
    const el = sheet(`<h3 style="margin:0">🔍 Find an order</h3>${field("q", "Order code, phone, customer name or shop", "", "text")}<div id="res" style="margin-top:10px"></div>`);
    const inp = el.querySelector("#q"); inp.focus(); let tm;
    inp.oninput = () => { clearTimeout(tm); tm = setTimeout(async () => {
      const q = inp.value.trim(); const box = el.querySelector("#res"); if (q.replace(/[#%_]/g, "").length < 2) { box.innerHTML = ""; return; }
      const d = await api("/api/ad/search", { q });
      box.innerHTML = d.orders.length ? d.orders.map((o) => `<div class="mrow" data-o="${o.id}"><div style="flex:1;min-width:0"><b>#${h(o.code)}</b> · ${h(o.shop)}<div class="sub">${h(o.customer)} · ${h(o.label)} · ${o.total} birr · ${o.age} min ago</div></div></div>`).join("") : `<div class="sub">No orders found.</div>`;
      box.querySelectorAll("[data-o]").forEach((r) => r.onclick = () => { closeSheet(); adOrderSheet(+r.dataset.o); });
    }, 300); };
  }
  function orderToolsSheet(id, o) {
    const open = o.can_cancel;
    const el = sheet(`<h3 style="margin:0">🛠 Order #${h(o.code)} tools</h3><div class="sub">Every action needs a reason and is saved in the audit log.</div>
      ${field("rs", "Reason (required)", "", "text", "e.g. shop phoned me")}
      ${open ? `<label class="sub" style="display:block;margin-top:12px">Move the order to</label><div class="seg" id="stg">${[["awaiting_shop", "Awaiting shop"], ["preparing", "Preparing"], ["ready", "Ready"], ["picked_up", "On the way"]].map((x) => `<button class="opt" data-to="${x[0]}">${x[1]}</button>`).join("")}</div>
      ${o.rider ? `<button class="btn ghost" id="un" style="margin-top:10px">↩ Take rider off & re-dispatch</button>` : ""}` : ""}
      <div style="display:flex;gap:8px;align-items:end;margin-top:6px"><div style="flex:1">${field("am", "Refund to wallet (birr)", "", "number")}</div><button class="chip" id="rf" style="height:44px">💰 Refund</button></div>
      <button class="btn ghost" id="nt" style="margin-top:10px">📝 Just add a note</button>
      <button class="btn ghost" id="hs" style="margin-top:10px">${ic("history", "xs")} Show timeline & history</button><div id="hist"></div>`);
    withParent(el, () => adOrderSheet(id));
    const go_ = async (data, msg) => { const j = await act(`/api/ad/order/${id}/force`, { ...data, reason: val(el, "rs") }, msg);
      if (j.code === "reason") toast("Write a reason first (at least 3 letters)"); else if (j.code === "ok") { closeSheet(); refresh(); } return j; };
    el.querySelectorAll("[data-to]").forEach((b) => b.onclick = () => go_({ act: "status", to: b.dataset.to }, "Order moved ✅"));
    const un = el.querySelector("#un"); if (un) un.onclick = () => go_({ act: "unassign" }, "Rider removed, re-dispatching");
    el.querySelector("#rf").onclick = () => go_({ act: "refund", amount: val(el, "am") }, "Refunded to wallet ✅");
    el.querySelector("#nt").onclick = () => go_({ act: "note" }, "Note saved");
    el.querySelector("#hs").onclick = async () => {
      const d = await api(`/api/ad/order/${id}/history`);
      el.querySelector("#hist").innerHTML = `<div class="card" style="margin-top:10px">${d.times.map((t) => `<div class="mrow"><div style="flex:1">${h(t.label)}</div><span class="sub">${h(t.at)}</span></div>`).join("")}
        ${d.ledger.length ? `<div class="sub" style="margin-top:8px"><b>Money booked</b></div>${d.ledger.map((l) => `<div class="mrow"><div style="flex:1">${h(l.party)} · ${h(l.kind)}</div><b>${l.amount}</b></div>`).join("")}` : ""}
        ${d.admin.length ? `<div class="sub" style="margin-top:8px"><b>Admin actions</b></div>${d.admin.map((a) => `<div class="sub">${h(a.at)} · ${h(a.who)} · ${h(a.action)} ${h(a.detail)}</div>`).join("")}` : ""}</div>`;
    };
  }
  async function auditSheet(q, off) {
    const d = await api("/api/ad/audit", { q, offset: off });
    const el = sheet(`<h3 style="margin:0">${ic("history", "sm")} Audit log</h3><div class="sub">Every admin action, newest first.</div>${field("aq", "Search (action, name, order…)", q, "text")}
      <div style="margin-top:8px">${d.rows.map((r) => `<div class="mrow" style="align-items:flex-start"><div style="flex:1;min-width:0"><b>${h(r.action)}</b><div class="sub" style="word-break:break-word">${h(r.who)} · ${h(r.detail)}</div></div><span class="sub" style="white-space:nowrap">${h(r.at)}</span></div>`).join("") || `<div class="sub">Nothing yet.</div>`}</div>
      <div style="display:flex;gap:8px;margin-top:10px">${off ? `<button class="btn ghost" id="pv">← Newer</button>` : ""}${d.more ? `<button class="btn ghost" id="nx">Older →</button>` : ""}</div>`);
    const inp = el.querySelector("#aq"); inp.onkeydown = (e) => { if (e.key === "Enter") { closeSheet(); auditSheet(inp.value.trim(), 0); } };
    const nx = el.querySelector("#nx"); if (nx) nx.onclick = () => { closeSheet(); auditSheet(q, d.next); };
    const pv = el.querySelector("#pv"); if (pv) pv.onclick = () => { closeSheet(); auditSheet(q, Math.max(0, off - 40)); };
  }
  async function scoreSheet(days) {
    const d = await api("/api/ad/scorecards", { days });
    const warn = (w) => w.length ? `<div class="sub" style="color:var(--bad)">⚠ ${w.map(h).join(" · ")}</div>` : "";
    const el = sheet(`<h3 style="margin:0">${ic("star", "sm")} Scorecards</h3><div class="seg" id="dy" style="margin-top:8px">${[7, 30, 90].map((x) => `<button class="opt ${x === d.days ? "on" : ""}" data-d="${x}">${x} days</button>`).join("")}</div>
      <div class="group" style="margin-left:0">Shops</div>${d.shops.map((s) => `<div class="card" style="margin:6px 0"><div style="display:flex;justify-content:space-between"><b>${h(s.name)}${s.status === "suspended" ? " ⛔" : ""}</b><span class="sub">${s.rating ? "★ " + s.rating + " (" + s.reviews + ")" : "no ratings"}</span></div>
        <div class="sub">${s.orders} orders · ${s.delivered} delivered · ${s.cancel_pct}% cancelled · ${s.sales} birr${s.accept_min != null ? " · accepts in " + s.accept_min + " min" : ""}${s.total_min != null ? " · " + s.total_min + " min door to door" : ""}</div>${warn(s.warn)}
        ${s.status === "active" && s.warn.length ? `<button class="chip" data-susp="shop:${s.id}" style="margin-top:6px">⛔ Suspend shop</button>` : ""}</div>`).join("") || `<div class="sub">No shops.</div>`}
      <div class="group" style="margin-left:0">Riders</div>${d.riders.map((r) => `<div class="card" style="margin:6px 0"><div style="display:flex;justify-content:space-between"><b>${r.online ? "🟢" : "⚪"} ${h(r.name)}${r.status === "suspended" ? " ⛔" : ""}</b><span class="sub">${r.rating ? "★ " + r.rating + " (" + r.reviews + ")" : "no ratings"}</span></div>
        <div class="sub">${r.deliveries} deliveries${r.delivery_min != null ? " · " + r.delivery_min + " min avg" : ""} · tips ${r.tips} · ${r.declined} declined/dropped</div>${warn(r.warn)}
        ${r.status === "active" && r.warn.length ? `<button class="chip" data-susp="rider:${r.id}" style="margin-top:6px">⛔ Suspend rider</button>` : ""}</div>`).join("") || `<div class="sub">No riders.</div>`}`);
    el.querySelectorAll("#dy .opt").forEach((b) => b.onclick = () => { closeSheet(); scoreSheet(+b.dataset.d); });
    el.querySelectorAll("[data-susp]").forEach((b) => b.onclick = async () => {
      if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Tap again to suspend"; return; }
      const [k, id] = b.dataset.susp.split(":"); const j = await act(`/api/ad/${k}/${id}/suspend`, {}, "Suspended"); if (j.code !== "err") { closeSheet(); scoreSheet(days); }
    });
  }
  async function statementSheet(party, id) {
    const d = await api("/api/ad/statement", { party, id });
    sheet(`<h3 style="margin:0">${h(d.name)}</h3><div class="sub">Unpaid lines · total <b>${d.total}</b> birr</div><div style="margin-top:8px">${d.lines.map((l) => `<div class="mrow"><div style="flex:1;min-width:0">${l.code ? "#" + h(l.code) + " · " : ""}${h(l.kind)}<div class="sub">${h(l.at)}</div></div><b style="${l.amount < 0 ? "color:var(--bad)" : ""}">${l.amount}</b></div>`).join("") || `<div class="sub">Nothing owed.</div>`}</div>`);
  }
  async function payHistorySheet() {
    const d = await api("/api/ad/payouts");
    sheet(`<h3 style="margin:0">${ic("history", "sm")} Payout history</h3><div style="margin-top:8px">${d.rows.map((r) => `<div class="mrow"><div style="flex:1;min-width:0"><b>${h(r.name)}</b><div class="sub">${r.party === "shop" ? "Shop" : "Rider"} · ${h(r.at)} · by ${h(r.by)}</div></div><b>${r.amount}</b></div>`).join("") || `<div class="sub">No payouts yet.</div>`}</div>`);
  }
  async function adTickets(body) {
    const scope = M.tscope || "open", d = await api("/api/ad/tickets", { scope });
    body.innerHTML = `<div class="seg" style="margin:10px 16px 0"><button class="opt ${scope === "open" ? "on" : ""}" data-sc="open">Open</button><button class="opt ${scope === "closed" ? "on" : ""}" data-sc="closed">Closed</button></div>
      <div class="card" style="padding:4px 14px">${d.tickets.map((t) => `<div class="mrow" data-t="${t.id}"><div style="flex:1;min-width:0"><b>${t.status === "open" ? "🔴" : "✅"} #${t.id}</b> · ${h(t.kind)}${t.order ? " · order #" + h(t.order) : ""}<div class="sub" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${h(t.user)} · ${t.age} min · ${h(t.text)}</div></div><span class="sub">›</span></div>`).join("") || `<div class="empty"><div class="bigic">${ic("ticket")}</div>${scope === "open" ? "No open tickets." : "Nothing closed yet."}</div>`}</div>`;
    body.querySelectorAll("[data-sc]").forEach((b) => b.onclick = () => { M.tscope = b.dataset.sc; refresh(); });
    body.querySelectorAll("[data-t]").forEach((r) => r.onclick = () => ticketSheet(+r.dataset.t));
    every(20000, refresh);
  }
  async function ticketSheet(id) {
    let t; try { t = (await api("/api/ad/ticket/" + id)).ticket; } catch (e) { toast("Could not open ticket (" + String(e.message || e).slice(0, 80) + ")"); return; }
    const open = t.status === "open";
    const el = sheet(`<h3 style="margin:0">🎫 Ticket #${t.id} · ${h(t.kind)}</h3><div class="sub">${h(t.user)} (id ${t.user_id}) · ${h(t.created)}${t.order ? ` · order #${h(t.order)} (${h(t.order_info)})` : ""}</div>
      <div class="card" style="margin:10px 0;white-space:pre-wrap">${h(t.text)}</div>
      ${t.photo ? `<img class="shot" src="${h(t.photo)}" alt="attachment">` : ""}
      ${t.note ? `<div class="sub">Last note: ${h(t.note)}</div>` : ""}
      ${t.order_id ? `<button class="chip" id="oo" style="margin-bottom:6px">📦 Open order #${h(t.order)}</button>` : ""}
      <label class="sub" style="display:block;margin-top:12px">Reply to the user (sent in the bot chat)</label><textarea class="field" id="rp" rows="3" maxlength="1000" style="resize:none"></textarea>
      <button class="btn" id="send" style="margin-top:8px">💬 Send reply</button>
      ${open ? `<div style="display:flex;gap:8px;margin-top:12px;align-items:end"><div style="flex:1">${field("rf", "Refund to wallet (birr)", "", "number")}</div><button class="chip" id="refund" style="height:44px">💰 Refund + close</button></div>
      <button class="btn ghost" id="close" style="margin-top:12px">✅ Close ticket</button>` : `<div class="sub" style="margin-top:12px">This ticket is closed.</div>`}`);
    const oo = el.querySelector("#oo"); if (oo) oo.onclick = () => { closeSheet(); adOrderSheet(t.order_id); };
    el.querySelector("#send").onclick = async () => { const j = await act("/api/ad/ticket/" + id + "/reply", { text: val(el, "rp") }, "Reply sent ✅"); if (j.code === "ok") el.querySelector("#rp").value = ""; };
    const rf = el.querySelector("#refund"); if (rf) rf.onclick = async () => { const j = await act("/api/ad/ticket/" + id + "/refund", { amount: val(el, "rf") }, "Refunded and closed ✅"); if (j.code === "ok") { closeSheet(); refresh(); } };
    const cl = el.querySelector("#close"); if (cl) cl.onclick = async () => { const j = await act("/api/ad/ticket/" + id + "/close", {}, "Closed"); if (j.code === "ok") { closeSheet(); refresh(); } };
  }
  const BC = { aud: "all", text: "" };
  async function broadcastSheet() {
    const d = await api("/api/ad/broadcast/info"); let aud = BC.aud, when = BC.when || 0;
    const all = d.audiences.concat(d.shops), nameOf = (k) => (all.find((x) => x.key === k) || {}).name || k;
    const WHEN = [[0, "Now"], [60, "In 1 hour"], [1440, "Tomorrow"], [4320, "In 3 days"]];
    const el = sheet(`<h3 style="margin:0">📣 Send an announcement</h3><div class="sub">Goes to the Telegram chat of everyone in the group you pick.</div>
      <div class="seg" id="aud" style="margin-top:10px">${d.audiences.map((a) => `<button class="opt ${a.key === aud ? "on" : ""}" data-a="${a.key}">${h(a.name)} (${a.count})</button>`).join("")}</div>
      ${d.shops.length ? `<label class="sub" style="display:block;margin-top:10px">Or customers of one shop</label><select class="field" id="shp"><option value="">— choose a shop —</option>${d.shops.map((x) => `<option value="${x.key}" ${x.key === aud ? "selected" : ""}>${h(x.name)} (${x.count})</option>`).join("")}</select>` : ""}
      <textarea class="field" id="bt" rows="5" maxlength="3500" placeholder="Write your message…" style="resize:none;margin-top:10px">${h(BC.text)}</textarea>
      <label class="sub" style="display:block;margin-top:6px">When</label><div class="seg" id="wh">${WHEN.map((x) => `<button class="opt ${x[0] === when ? "on" : ""}" data-w="${x[0]}">${x[1]}</button>`).join("")}</div>
      <div style="display:flex;gap:8px;margin-top:10px"><button class="btn ghost" id="test">Send test to me</button><button class="btn" id="go">Send…</button></div>
      ${d.history.length ? `<div class="sub" style="margin-top:14px"><b>Recent</b></div>${d.history.map((b) => `<div class="mrow"><div style="flex:1;min-width:0"><div style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${h(b.text)}</div><div class="sub">${h(b.audience)} · ${b.status === "scheduled" ? "⏰ " + h(b.at) : b.age + " min ago"}</div></div>${b.status === "scheduled" ? `<button class="chip" data-cx="${b.id}">Cancel</button>` : `<span class="sub">${b.ok}/${b.total}${b.fail ? " · " + b.fail + " failed" : ""}</span>`}</div>`).join("")}` : ""}`);
    const mark = () => { el.querySelectorAll("#aud .opt").forEach((x) => x.classList.toggle("on", x.dataset.a === aud)); const sp = el.querySelector("#shp"); if (sp) sp.value = aud.startsWith("shop:") ? aud : ""; };
    el.querySelectorAll("#aud .opt").forEach((b) => b.onclick = () => { aud = BC.aud = b.dataset.a; mark(); });
    const sp = el.querySelector("#shp"); if (sp) sp.onchange = () => { if (sp.value) { aud = BC.aud = sp.value; mark(); } };
    el.querySelectorAll("#wh .opt").forEach((b) => b.onclick = () => { when = BC.when = +b.dataset.w; el.querySelectorAll("#wh .opt").forEach((x) => x.classList.toggle("on", x === b)); });
    el.querySelectorAll("[data-cx]").forEach((b) => b.onclick = async () => { await act("/api/ad/broadcast/" + b.dataset.cx + "/cancel", {}, "Cancelled"); closeSheet(); broadcastSheet(); });
    el.querySelector("#test").onclick = async () => { await act("/api/ad/broadcast/send", { audience: "me", text: val(el, "bt") }, "Test sent to your chat"); };
    el.querySelector("#go").onclick = () => {
      const text = val(el, "bt").trim(), a = all.find((x) => x.key === aud); BC.text = text;
      if (!text) { toast("Write a message first"); return; }
      if (!a) { toast("Pick who should get it"); return; }
      const later = when ? WHEN.find((x) => x[0] === when)[1].toLowerCase() : "";
      const c = sheet(`<h3 style="margin:0 0 6px">${when ? "Schedule for " + later : "Send"} to ${a.count} people?</h3><div class="sub">${h(nameOf(aud))} — ${when ? "you can cancel it until it is sent." : "this cannot be undone."}</div><div class="card" style="margin:10px 0;white-space:pre-wrap;max-height:30vh;overflow:auto">${h(text)}</div><div style="display:flex;gap:8px"><button class="btn ghost" id="no">Back</button><button class="btn" id="yes">${when ? "Yes, schedule" : "Yes, send"}</button></div>`);
      withParent(c, broadcastSheet); c.querySelector("#no").onclick = () => window.sheetBack();
      c.querySelector("#yes").onclick = async () => {
        const j = await api("/api/ad/broadcast/send", { audience: aud, text, in_minutes: when }); BC.text = ""; BC.when = 0;
        closeSheet();
        if (j.code === "ok") toast(j.scheduled ? "Scheduled ⏰" : "Sending to " + j.total + " people… 📣"); else toast(j.code === "busy" ? "Another broadcast is still sending" : j.code === "empty" ? "Nobody in that group" : "Check the message");
      };
    };
  }
  async function bannersSheet() {
    const d = await api("/api/ad/banners");
    const el = sheet(`<h3 style="margin:0">${ic("star", "sm")} Banners</h3><div class="sub">Shown at the top of the customer home screen. Tap opens a shop or a link.</div>
      ${d.banners.map((b) => `<div class="card" style="margin:8px 0 0"><div style="display:flex;gap:10px;align-items:center"><div style="font-size:24px">${h(b.emoji)}</div><div style="flex:1;min-width:0"><b>${h(b.title)}</b><div class="sub">${h(b.text)}</div><div class="sub">${{ live: "🟢 Live", off: "⚪ Off", ended: "⌛ Ended", scheduled: "⏰ Scheduled" }[b.state]}${b.ends ? " · until " + h(b.ends) : ""}</div></div></div>
        <div style="display:flex;gap:8px;margin-top:8px"><button class="chip" data-t="${b.id}">${b.active ? "Turn off" : "Turn on"}</button><button class="chip" data-d="${b.id}" style="color:var(--bad)">Delete</button></div></div>`).join("")}
      <div class="group" style="margin-left:0">New banner</div>${field("bti", "Title", "", "text", "Eid sale — 20% off")}${field("btx", "Short text (optional)", "", "text")}${field("bem", "Emoji", "🎉", "text")}
      <label class="sub" style="display:block;margin-top:10px">Opens shop (optional)</label><select class="field" id="bsh"><option value="0">— none —</option>${d.shops.map((s) => `<option value="${s.id}">${h(s.name)}</option>`).join("")}</select>
      ${field("bu", "Or a link starting with https:// (optional)", "", "text")}${field("bd", "Run for how many days? (0 = until you turn it off)", "7", "number")}
      <button class="btn" id="bs" style="margin-top:12px">Add banner</button>`);
    el.querySelectorAll("[data-t]").forEach((b) => b.onclick = async () => { await act("/api/ad/banner/" + b.dataset.t + "/toggle", {}, "Done ✅"); closeSheet(); bannersSheet(); });
    el.querySelectorAll("[data-d]").forEach((b) => b.onclick = async () => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Tap again to delete"; return; } await act("/api/ad/banner/" + b.dataset.d + "/delete", {}, "Deleted"); closeSheet(); bannersSheet(); });
    el.querySelector("#bs").onclick = async () => {
      const j = await act("/api/ad/banner/save", { title: val(el, "bti"), text: val(el, "btx"), emoji: val(el, "bem"), shop_id: +el.querySelector("#bsh").value, url: val(el, "bu"), days: val(el, "bd") }, "Banner added ✅");
      if (j.code === "ok") { closeSheet(); bannersSheet(); }
    };
  }
  async function restoreSheet() {
    const d = await api("/api/ad/backups");
    const el = sheet(`<h3 style="margin:0">♻ Restore a backup</h3><div class="sub" style="color:var(--bad)">This replaces ALL current data (orders, users, money) with the backup. A safety copy of today's data is saved first.</div>
      ${d.files.map((f) => `<div class="mrow" data-n="${h(f.name)}"><div style="flex:1;min-width:0"><b>${f.safety ? "🛟 Safety copy" : "🗄 Backup"}</b><div class="sub">${h(f.at)} · ${f.kb} KB</div></div><span class="sub">${ic("chev", "xs")}</span></div>`).join("") || `<div class="sub" style="margin-top:10px">No backups yet. Tap “Back up database now” first.</div>`}`);
    el.querySelectorAll("[data-n]").forEach((r) => r.onclick = () => {
      const name = r.dataset.n, c = sheet(`<h3 style="margin:0 0 6px">Restore this backup?</h3><div class="sub">${h(r.querySelector(".sub").textContent)} — everything after that time will be lost (a safety copy is kept). Type <b>RESTORE</b> to confirm.</div>${field("cf", "Type RESTORE", "", "text")}<div style="display:flex;gap:8px;margin-top:12px"><button class="btn ghost" id="no">Back</button><button class="btn" id="yes" style="background:var(--bad)">Restore now</button></div>`);
      withParent(c, restoreSheet); c.querySelector("#no").onclick = () => window.sheetBack();
      c.querySelector("#yes").onclick = async () => { const j = await act("/api/ad/backups/restore", { name, confirm: val(c, "cf") }); if (j.code === "ok") { toast("Restored ✅ Reloading…"); setTimeout(() => location.reload(), 900); } else if (j.code === "confirm") toast("Type RESTORE to confirm"); else if (j.code && j.code !== "err") toast("That file cannot be restored (" + j.code + ")"); };
    });
  }
  async function promoSheet(sid) {
    const d = await api("/api/mg/shop/" + sid + "/promos");
    const el = sheet(`<h3 style="margin:0">🏷 Promo codes</h3><div class="sub">Discounts are paid by your shop and taken off your next payout.</div>
      ${d.promos.map((p) => `<div class="mrow"><div style="flex:1;min-width:0"><b>${h(p.code)}</b> <span class="pill ${p.state === "live" ? "open" : "shut"}">${h(p.state)}</span><div class="sub">${h(p.text)} · used ${p.uses}${p.expires ? " · until " + h(p.expires) : ""}</div></div><button class="chip" data-tg="${h(p.code)}">${p.active ? "⏸ Pause" : "▶ Resume"}</button></div>`).join("") || `<div class="sub" style="margin:10px 0">No codes yet.</div>`}
      <button class="btn" id="new" style="margin-top:12px">➕ New code</button>`);
    el.querySelectorAll("[data-tg]").forEach((b) => b.onclick = async () => { await act("/api/mg/shop/" + sid + "/promo/" + b.dataset.tg + "/toggle", {}, "Updated"); promoSheet(sid); });
    el.querySelector("#new").onclick = () => {
      let kind = "percent";
      const f = sheet(`<h3 style="margin:0">New promo code</h3>${field("c", "Code (letters/numbers, 3–16)", "", "text", "FASIKA10")}
        <label class="sub" style="display:block;margin-top:10px">Type</label><div class="seg" id="k"><button class="opt on" data-k="percent">% off</button><button class="opt" data-k="fixed">Birr off</button><button class="opt" data-k="free_delivery">Free delivery</button></div>
        <div id="vw">${field("v", "Percent off (1–50)", "10", "number")}</div>${field("mo", "Minimum order (birr, 0 = none)", "0", "number")}${field("mu", "Max uses in total (0 = unlimited)", "0", "number")}${field("dy", "Valid for how many days (0 = no end)", "0", "number")}
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px"><span>First order only</span>${sw("fo", false)}</div>
        <button class="btn" id="ok" style="margin-top:14px">Create code</button>`);
      bindSw(f); withParent(f, () => promoSheet(sid));
      f.querySelectorAll("#k .opt").forEach((b) => b.onclick = () => { kind = b.dataset.k; f.querySelectorAll("#k .opt").forEach((x) => x.classList.toggle("on", x === b));
        f.querySelector("#vw").style.display = kind === "free_delivery" ? "none" : ""; f.querySelector("#vw label").textContent = kind === "percent" ? "Percent off (1–50)" : "Birr off (1–500)"; });
      f.querySelector("#ok").onclick = async () => {
        const j = await act("/api/mg/shop/" + sid + "/promo/new", { code: val(f, "c"), kind, value: num(f, "v"), min_order: num(f, "mo"), max_uses: num(f, "mu"), days: num(f, "dy"), first: f.querySelector("#fo").dataset.on === "1" }, "Code created ✅");
        if (j.code === "ok") promoSheet(sid); else if (j.code === "taken") toast("That code is already used"); else if (j.code === "limit") toast("Too many active codes — pause one first");
      };
    };
  }
  async function zonesSheet() {
    const d = await api("/api/ad/zones");
    const el = sheet(`<h3 style="margin:0">📍 Delivery zones & peak pricing</h3>
      <div class="sub">Normal fee: ${d.base.base} + ${d.base.per_km}/km (min ${d.base.min}). A zone adds a surcharge or sets a flat fee for orders delivered inside its circle.</div>
      ${d.zones.map((z) => `<div class="mrow" data-z="${z.id}"><div style="flex:1;min-width:0"><b>${h(z.name)}</b> ${z.active ? "" : '<span class="pill shut">off</span>'}<div class="sub">${z.radius} km radius · ${z.flat ? "flat " + z.flat : "+" + z.extra} birr</div></div><span class="sub">›</span></div>`).join("") || `<div class="sub" style="margin:10px 0">No zones yet.</div>`}
      <button class="btn" id="nz" style="margin-top:10px">➕ Add zone</button>
      <div class="card" style="margin:14px 0 0"><b>⏰ Peak pricing ${d.peak_now ? "(active now)" : ""}</b><div class="sub" style="margin:4px 0 8px">Fee × ${d.peak.peak_multiplier} between ${d.peak.peak1_from}:00–${d.peak.peak1_to}:00 and ${d.peak.peak2_from}:00–${d.peak.peak2_to}:00. ${d.peak.peak_multiplier > 1 ? "" : "Currently off."}</div><button class="chip" id="pk">Edit peak pricing</button></div>`);
    el.querySelector("#nz").onclick = () => zoneForm(null);
    el.querySelectorAll("[data-z]").forEach((r) => r.onclick = () => zoneForm(d.zones.find((z) => z.id === +r.dataset.z)));
    el.querySelector("#pk").onclick = () => {
      const p = d.peak, f = sheet(`<h3 style="margin:0">Peak pricing</h3><div class="sub">Set the multiplier to 1 to turn it off. Hours use Ethiopia time (24h).</div>${field("m", "Multiplier (e.g. 1.3 = +30%)", p.peak_multiplier, "number")}
        <div style="display:flex;gap:10px"><div style="flex:1">${field("a1", "Window 1 from", p.peak1_from, "number")}</div><div style="flex:1">${field("b1", "to", p.peak1_to, "number")}</div></div>
        <div style="display:flex;gap:10px"><div style="flex:1">${field("a2", "Window 2 from", p.peak2_from, "number")}</div><div style="flex:1">${field("b2", "to", p.peak2_to, "number")}</div></div><button class="btn" id="ok" style="margin-top:14px">Save</button>`);
      withParent(f, zonesSheet);
      f.querySelector("#ok").onclick = async () => {
        for (const [k, id] of [["peak_multiplier", "m"], ["peak1_from", "a1"], ["peak1_to", "b1"], ["peak2_from", "a2"], ["peak2_to", "b2"]]) { const j = await act("/api/ad/settings/save", { key: k, value: val(f, id) }); if (j.code !== "ok") return; }
        toast("Saved ✅"); zonesSheet();
      };
    };
  }
  function zoneForm(z) {
    z = z || { name: "", lat: "", lng: "", radius: 1, extra: 0, flat: 0, active: true };
    const f = sheet(`<h3 style="margin:0">${z.id ? "Edit" : "New"} zone</h3>${field("n", "Zone name (e.g. Kebele 03, Airport road)", z.name)}
      <button class="chip" id="loc" style="margin-top:10px">📍 Use my current location as the centre</button><div class="sub" id="lt" style="margin-top:4px">${z.lat ? "Centre: " + (+z.lat).toFixed(4) + ", " + (+z.lng).toFixed(4) : "No centre set yet"}</div>
      ${field("r", "Radius (km, 0.2–30)", z.radius, "number")}${field("e", "Extra fee (birr added to the delivery fee)", z.extra, "number")}${field("fl", "OR flat fee (birr, replaces the normal fee; 0 = not used)", z.flat, "number")}
      <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px"><span>Active</span>${sw("ac", z.active)}</div>
      <button class="btn" id="ok" style="margin-top:14px">Save zone</button>${z.id ? `<button class="btn ghost" id="del" style="margin-top:8px;color:var(--bad)">Delete zone</button>` : ""}`);
    bindSw(f); withParent(f, zonesSheet); let pos = z.lat ? { lat: z.lat, lng: z.lng } : null;
    f.querySelector("#loc").onclick = async () => { try { const p = await getLocation(); pos = { lat: p.latitude, lng: p.longitude }; f.querySelector("#lt").textContent = "Centre: " + pos.lat.toFixed(4) + ", " + pos.lng.toFixed(4); } catch (e) { toast("Could not get location"); } };
    f.querySelector("#ok").onclick = async () => {
      const j = await act("/api/ad/zone/save", { id: z.id, name: val(f, "n"), lat: pos && pos.lat, lng: pos && pos.lng, radius: val(f, "r"), extra: val(f, "e"), flat: val(f, "fl"), active: f.querySelector("#ac").dataset.on === "1" }, "Zone saved ✅");
      if (j.code === "ok") zonesSheet();
    };
    const d = f.querySelector("#del"); if (d) d.onclick = async () => { await act("/api/ad/zone/" + z.id + "/delete", {}, "Zone deleted"); zonesSheet(); };
  }
  async function reviewsPanel(sid) {
    const d = await api("/api/mg/shop/" + sid + "/reviews");
    const el = sheet(`<h3 style="margin:0">⭐ Reviews · ${h(d.name)}</h3>${window.reviewsHtml(d, d.admin)}`);
    el.querySelectorAll("[data-hide]").forEach((b) => b.onclick = async () => { await act("/api/ad/review/" + b.dataset.hide + "/hide", {}, "Review hidden"); reviewsPanel(sid); });
  }
  async function shopAlertSheet(sid) {
    const d = await api("/api/mg/shop/" + sid + "/alerts", {});
    const opts = [{ id: -1, name: "Follow platform", desc: "Use the strength set by the admin (now: " + d.levels.find((x) => x.id === d.platform).name + ")" }].concat(d.levels);
    const el = sheet(`<h3 style="margin:0">🔔 New-order alerts</h3><div class="sub">Until you tap Accept or Reject, we keep reminding you. Stronger = faster and louder reminders.</div>
      ${opts.map((o) => `<div class="mrow" data-l="${o.id}"><div style="flex:1;min-width:0"><b>${h(o.name)}</b><div class="sub">${h(o.desc)}</div></div>${o.id === d.level ? '<span class="pill open">On</span>' : ""}</div>`).join("")}`);
    el.querySelectorAll("[data-l]").forEach((r) => r.onclick = async () => { await act("/api/mg/shop/" + sid + "/alerts", { level: +r.dataset.l }, "Saved ✅"); shopAlertSheet(sid); });
  }
  async function autoPaySheet() {
    const d = await api("/api/ad/autopay", {}), s = d.settings;
    const el = sheet(`<h3 style="margin:0">🤖 Automatic payment check</h3>
      <div class="sub">Customers paste their Telebirr/CBE transaction ID. The bot reads the receipt and approves if the amount and receiver match. Anything unclear goes to your normal review list. Turn it off to review everything by hand.</div>
      <div style="display:flex;justify-content:space-between;align-items:center;margin:14px 0 4px"><b>Automatic checking</b>${sw("on", !!s.auto_pay)}</div>
      <div class="sub">Last 7 days: ${d.stats.auto} auto-approved · ${d.stats.manual} reviewed by hand · ${d.stats.refused} refused</div>
      ${field("rc", "Your receiver names / last digits (comma separated)", s.auto_pay_receivers, "text", "Jo Tesfaye, 0911, 1234")}
      ${field("cb", "Your CBE account number (optional)", s.auto_pay_cbe_account, "text")}
      ${field("mx", "Above this order total, always review by hand (birr)", s.auto_pay_max, "number")}
      ${field("ag", "Refuse receipts older than (hours)", s.auto_pay_max_age_h, "number")}
      <button class="btn" id="ok" style="margin-top:14px">Save</button>
      <div class="card" style="margin:14px 0 0"><b>🔎 Test a receipt</b><div class="sub" style="margin:4px 0">Paste a real transaction ID and the amount it should be. Shows what the bot can read.</div>${field("tr", "Transaction ID or link", "", "text")}${field("ta", "Amount (birr)", "", "number")}<button class="chip on" id="tt" style="margin-top:8px">Test</button><pre class="rep" id="tres" style="margin-top:8px;display:none"></pre></div>`);
    bindSw(el);
    el.querySelector("#ok").onclick = async () => {
      const pairs = [["auto_pay", el.querySelector("#on").dataset.on], ["auto_pay_receivers", val(el, "rc")], ["auto_pay_cbe_account", val(el, "cb")], ["auto_pay_max", val(el, "mx")], ["auto_pay_max_age_h", val(el, "ag")]];
      if (el.querySelector("#on").dataset.on === "1" && !val(el, "rc").trim()) { toast("Add your receiver name or digits first"); return; }
      for (const [k, v] of pairs) { const j = await act("/api/ad/settings/save", { key: k, value: v }); if (j.code !== "ok") return; }
      toast("Saved ✅"); closeSheet();
    };
    el.querySelector("#tt").onclick = async () => {
      await act("/api/ad/settings/save", { key: "auto_pay_receivers", value: val(el, "rc") }); await act("/api/ad/settings/save", { key: "auto_pay_cbe_account", value: val(el, "cb") });
      const j = await api("/api/ad/autopay/test", { ref: val(el, "tr"), amount: val(el, "ta") }), r = j.res, box = el.querySelector("#tres"); box.style.display = "";
      const say = { ok: "✅ Would be approved", unreadable: "⚠️ Could not read it — would go to manual review", wrong_amount: "❌ Amount too low", wrong_receiver: "❌ Different receiver", too_old: "❌ Too old", not_completed: "❌ Not completed", invalid: "❌ Receipt not found", bad_ref: "❌ Not a valid ID/link" }[r.code] || r.code;
      box.textContent = say + (r.provider ? "\nProvider: " + r.provider : "") + (r.amount != null ? "\nAmount read: " + r.amount : "") + (r.receiver ? "\nReceiver read: " + r.receiver : "") + (r.detail ? "\n" + r.detail : "");
    };
  }
  async function alertSheet() {
    const d = await api("/api/ad/alerts", {});
    const el = sheet(`<h3 style="margin:0">🔔 Order alerts</h3><div class="sub">How hard we push shops to answer a new order. Shops can also pick their own. A shop that ignores ${d.escalate} reminders is reported to you with its phone number; after ${d.timeout} min the order is cancelled.</div>
      ${d.levels.map((o) => `<div class="mrow" data-l="${o.id}"><div style="flex:1;min-width:0"><b>${h(o.name)}</b><div class="sub">${h(o.desc)}</div></div>${o.id === d.level ? '<span class="pill open">On</span>' : ""}</div>`).join("")}
      ${field("es", "Tell me after this many ignored reminders", d.escalate, "number")}<button class="btn ghost" id="se" style="margin-top:8px">Save</button>
      <div class="sub" style="margin-top:12px">Tip: aggressive and maximum need the 1-minute cron job running.</div>`);
    el.querySelectorAll("[data-l]").forEach((r) => r.onclick = async () => { await act("/api/ad/settings/save", { key: "alert_level", value: r.dataset.l }, "Saved ✅"); alertSheet(); });
    el.querySelector("#se").onclick = async () => { const j = await act("/api/ad/settings/save", { key: "shop_escalate_after", value: val(el, "es") }, "Saved ✅"); if (j.code === "ok") alertSheet(); };
  }
  // ---- shared: show a one-time link with Copy / Share
  function linkSheet(title, sub, url, parent) {
    const el = sheet(`<h3 style="margin:0">${title}</h3><div class="sub">${sub}</div><div class="card" style="margin:12px 0;background:var(--bg)"><b style="word-break:break-all;user-select:all;font-size:14px">${h(url)}</b></div>
      <div style="display:flex;gap:8px"><button class="btn" id="cp">Copy link</button><button class="btn ghost" id="sh">Share</button></div>`);
    if (parent) withParent(el, parent);
    el.querySelector("#cp").onclick = async () => { try { await navigator.clipboard.writeText(url); toast("Copied ✅"); } catch (e) { toast("Press and hold the link to copy"); } };
    el.querySelector("#sh").onclick = () => { const u = "https://t.me/share/url?url=" + encodeURIComponent(url); if (tg && tg.openTelegramLink) tg.openTelegramLink(u); else window.open(u, "_blank"); };
  }
  async function customersSheet(q) {
    const d = await api("/api/ad/users", { q: q || "" });
    const el = sheet(`<h3 style="margin:0">👥 Customers</h3><div class="sub">${d.total} people. Search by name, phone, @username or Telegram ID.</div>
      <div style="display:flex;gap:8px;margin-top:8px"><input class="field" id="q" style="margin:0" placeholder="Search…" value="${h(q || "")}"><button class="btn" id="go" style="width:auto;padding:0 18px">Find</button></div>
      <div style="margin-top:8px">${d.users.map((u) => `<div class="mrow" data-u="${u.id}"><div style="flex:1;min-width:0"><b>${h(u.name || "—")}</b> ${u.blocked ? '<span class="pill shut">blocked</span>' : ""}<div class="sub">${h(u.phone || "no phone")} · id ${u.id}</div></div><span class="sub">›</span></div>`).join("") || `<div class="sub" style="padding:12px 0">No match.</div>`}</div>`);
    el.querySelector("#go").onclick = () => customersSheet(el.querySelector("#q").value.trim());
    el.querySelector("#q").onkeydown = (e) => { if (e.key === "Enter") el.querySelector("#go").click(); };
    el.querySelectorAll("[data-u]").forEach((r) => r.onclick = () => userSheet(+r.dataset.u, q));
  }
  async function userSheet(id, q) {
    const u = (await api("/api/ad/user/" + id)).user;
    const el = sheet(`<h3 style="margin:0">${h(u.name || "—")} ${u.admin ? "👑" : ""}</h3><div class="sub">id ${u.id}${u.username ? " · @" + h(u.username) : ""} · ${h(u.phone || "no phone")}</div>
      <div class="stats" style="margin:12px 0"><div><b>${u.delivered}</b><span>delivered</span></div><div><b>${u.spent}</b><span>birr spent</span></div><div><b>${u.cancels}</b><span>cancels</span></div></div>
      <div class="card" style="margin:0 0 10px"><div class="mrow" style="border:0;padding:4px 0"><span style="flex:1">💰 Wallet</span><b>${u.wallet} birr</b></div><div class="mrow" style="border:0;padding:4px 0"><span style="flex:1">⭐ Points</span><b>${u.points}</b></div><div class="mrow" style="border:0;padding:4px 0"><span style="flex:1">🚩 Open flags</span><b>${u.flags}</b></div></div>
      ${u.blocked ? '<div class="pill shut" style="margin-bottom:8px">⛔ Blocked — cannot order</div>' : ""}
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="chip ${u.blocked ? "on" : ""}" id="bl">${u.blocked ? "✅ Unblock" : "⛔ Block"}</button><button class="chip" id="wl">💰 Adjust wallet</button><button class="chip" id="dm">✉️ Message</button></div>
      <div class="group" style="margin-top:14px">Recent orders</div>${u.recent.map((r) => `<div class="mrow"><div style="flex:1"><b>#${h(r.code)}</b> · ${h(r.status)}<div class="sub">${h(r.at)}</div></div><b>${r.total}</b></div>`).join("") || '<div class="sub">None yet.</div>'}`);
    withParent(el, () => customersSheet(q));
    el.querySelector("#bl").onclick = async () => { const j = await act("/api/ad/user/" + id + "/block", {}, u.blocked ? "Unblocked" : "Blocked"); if (j.code === "ok") userSheet(id, q); else if (j.code === "admin") toast("Admins cannot be blocked"); };
    el.querySelector("#wl").onclick = () => {
      const f = sheet(`<h3 style="margin:0">💰 Adjust wallet</h3><div class="sub">Now ${u.wallet} birr. Use a minus number to remove money.</div>${field("am", "Amount (e.g. 50 or -50)", "", "number")}${field("rs", "Reason (optional)", "")}<button class="btn" id="ok" style="margin-top:14px">Apply</button>`);
      withParent(f, () => userSheet(id, q));
      f.querySelector("#ok").onclick = async () => {
        const j = await api("/api/ad/user/" + id + "/wallet", { amount: val(f, "am"), reason: val(f, "rs") });
        if (j.code === "ok") { toast("Wallet updated ✅"); userSheet(id, q); } else toast(j.code === "low" ? "Wallet has less than that" : "Enter a number (not 0)");
      };
    };
    el.querySelector("#dm").onclick = () => {
      const f = sheet(`<h3 style="margin:0">✉️ Message ${h(u.name)}</h3><div class="sub">Sent to them in Telegram as a Support message.</div><textarea class="field" id="tx" rows="4" maxlength="1000" style="margin-top:10px"></textarea><button class="btn" id="ok" style="margin-top:10px">Send</button>`);
      withParent(f, () => userSheet(id, q));
      f.querySelector("#ok").onclick = async () => { const j = await act("/api/ad/user/" + id + "/dm", { text: val(f, "tx") }, "Sent ✅"); if (j.code === "ok") userSheet(id, q); };
    };
  }
  async function profitSheet(days) {
    days = days || 7; const d = await api("/api/ad/profit", { days });
    const el = sheet(`<h3 style="margin:0">📈 Profit report</h3><div class="seg" style="margin-top:8px">${[[1, "Today"], [7, "7 days"], [30, "30 days"]].map((x) => `<button class="opt ${days === x[0] ? "on" : ""}" data-d="${x[0]}">${x[1]}</button>`).join("")}</div><pre class="rep" style="margin-top:10px">${h(d.text)}</pre>`);
    el.querySelectorAll("[data-d]").forEach((b) => b.onclick = () => profitSheet(+b.dataset.d));
  }
  async function flagsSheet() {
    const d = await api("/api/ad/flags");
    const el = sheet(`<h3 style="margin:0">🚩 Fraud flags</h3><div class="sub">Suspicious activity: reused receipts, shared phones, refund or promo abuse. A scan also runs every night. Resolve once you checked.</div>
      <button class="btn ghost" id="scan" style="margin-top:10px">🔍 Run fraud scan now</button>
      ${d.flags.map((f) => `<div class="card" style="margin:10px 0 0"><b>${h(f.kind.replace(/_/g, " "))}</b> <span class="sub">· ${h(f.at)}</span><div class="sub">${h(f.name || "user")} (id ${f.user}) — ${h(f.detail)}</div><div style="display:flex;gap:8px;margin-top:8px"><button class="chip" data-u="${f.user}">👤 Customer</button><button class="chip on" data-r="${f.id}">✔ Resolve</button></div></div>`).join("") || `<div class="sub" style="padding:14px 0">No open flags 🎉</div>`}`);
    el.querySelector("#scan").onclick = async () => { const j = await act("/api/ad/flags/scan", {}); if (j.code === "ok") { toast(j.new ? j.new + " new flag(s) found" : "Nothing new found ✅"); closeSheet(); flagsSheet(); } };
    el.querySelectorAll("[data-r]").forEach((b) => b.onclick = async () => { await act("/api/ad/flag/" + b.dataset.r + "/resolve", {}, "Resolved"); flagsSheet(); });
    el.querySelectorAll("[data-u]").forEach((b) => b.onclick = () => userSheet(+b.dataset.u));
  }
  async function dataSheet() {
    const el = sheet(`<h3 style="margin:0">🗄 Backups & exports</h3><div class="sub">Files are sent to you in the Telegram chat with the bot.</div>
      <button class="btn" id="bk" style="margin-top:12px">💾 Back up database now</button>
      <button class="btn ghost" id="rs" style="margin-top:12px">♻ Restore from a backup…</button><div class="group">CSV exports</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="chip" data-c="orders">📄 Orders (30 days)</button><button class="chip" data-c="ledger">📄 Ledger</button><button class="chip" data-c="users">📄 Users</button></div>`);
    el.querySelector("#rs").onclick = restoreSheet;
    el.querySelector("#bk").onclick = async () => { const j = await act("/api/ad/data/backup", {}, "Backup sent to your chat ✅"); if (j.code === "failed") toast("Backup failed — check the Error log"); };
    el.querySelectorAll("[data-c]").forEach((b) => b.onclick = async () => { const j = await act("/api/ad/data/" + b.dataset.c, {}, "Sent to your chat ✅"); if (j.code === "failed") toast("Export failed"); });
  }
  async function adPromosSheet() {
    const d = await api("/api/ad/promos");
    const el = sheet(`<h3 style="margin:0">🏷 Promo codes</h3><div class="sub">Platform codes are paid by you. Shop codes (marked) are paid by that shop.</div>
      ${d.promos.map((p) => `<div class="mrow"><div style="flex:1;min-width:0"><b>${h(p.code)}</b> <span class="pill ${p.active ? "open" : "shut"}">${p.active ? "live" : "paused"}</span>${p.shop ? ` <span class="sub">🏪 ${h(p.shop)}</span>` : ""}<div class="sub">${h(p.text)} · used ${p.uses}</div></div><button class="chip" data-tg="${h(p.code)}">${p.active ? "⏸" : "▶"}</button></div>`).join("") || '<div class="sub" style="padding:10px 0">No codes yet.</div>'}
      <button class="btn" id="new" style="margin-top:12px">➕ New platform code</button>`);
    el.querySelectorAll("[data-tg]").forEach((b) => b.onclick = async () => { await act("/api/ad/promo/" + b.dataset.tg + "/toggle", {}, "Updated"); adPromosSheet(); });
    el.querySelector("#new").onclick = () => {
      let kind = "percent";
      const f = sheet(`<h3 style="margin:0">New platform code</h3>${field("c", "Code (letters/numbers, 3–16)", "", "text", "WELCOME")}
        <div class="seg" id="k" style="margin-top:10px"><button class="opt on" data-k="percent">% off</button><button class="opt" data-k="fixed">Birr off</button><button class="opt" data-k="free_delivery">Free delivery</button></div>
        <div id="vw">${field("v", "Percent off (1–100)", "10", "number")}</div>${field("mo", "Minimum order (birr, 0 = none)", "0", "number")}${field("mu", "Max uses (0 = unlimited)", "0", "number")}${field("dy", "Valid for days (0 = no end)", "0", "number")}
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px"><span>First order only</span>${sw("fo", false)}</div><button class="btn" id="ok" style="margin-top:14px">Create code</button>`);
      bindSw(f); withParent(f, adPromosSheet);
      f.querySelectorAll("#k .opt").forEach((b) => b.onclick = () => { kind = b.dataset.k; f.querySelectorAll("#k .opt").forEach((x) => x.classList.toggle("on", x === b)); f.querySelector("#vw").style.display = kind === "free_delivery" ? "none" : ""; f.querySelector("#vw label").textContent = kind === "percent" ? "Percent off (1–100)" : "Birr off (1–5000)"; });
      f.querySelector("#ok").onclick = async () => {
        const j = await act("/api/ad/promo/new", { code: val(f, "c"), kind, value: num(f, "v"), min_order: num(f, "mo"), max_uses: num(f, "mu"), days: num(f, "dy"), first: f.querySelector("#fo").dataset.on === "1" }, "Code created ✅");
        if (j.code === "ok") adPromosSheet(); else if (j.code === "taken") toast("That code already exists");
      };
    };
  }
  async function adminsSheet() {
    const d = await api("/api/ad/admins");
    const el = sheet(`<h3 style="margin:0">👑 Admins</h3><div class="sub"><b>Full</b> admins can do everything. <b>Support</b> admins can handle orders, payments, tickets and riders, but cannot see profit, payouts, wallets, settings, promos, backups or other admins. Main admins (set on the server) are always full.</div>
      ${d.admins.map((a) => `<div class="mrow"><div style="flex:1"><b>${h(a.name || "—")}</b><div class="sub">id ${a.id}${a.root ? " · main admin" : ""}</div></div>${a.root ? "" : `<button class="chip" data-role="${a.id}:${a.role === "support" ? "full" : "support"}">${a.role === "support" ? "🎧 Support → make Full" : "👑 Full → make Support"}</button> <button class="chip" data-rm="${a.id}">Remove</button>`}</div>`).join("")}
      ${field("nid", "Add admin by Telegram ID (they must have started the bot)", "", "number")}<button class="btn" id="add" style="margin-top:10px">➕ Add admin</button>`);
    el.querySelectorAll("[data-role]").forEach((b) => b.onclick = async () => { const [id, role] = b.dataset.role.split(":"); const j = await act("/api/ad/admin/role", { id: +id, role }, "Role changed ✅"); if (j.code === "ok") adminsSheet(); });
    el.querySelectorAll("[data-rm]").forEach((b) => b.onclick = async () => { await act("/api/ad/admin/remove", { id: +b.dataset.rm }, "Removed"); adminsSheet(); });
    el.querySelector("#add").onclick = async () => { const j = await api("/api/ad/admin/add", { id: val(el, "nid") }); if (j.code === "ok") { toast("Admin added ✅"); adminsSheet(); } else toast(j.code === "nouser" ? "That person has not started the bot yet" : "Not possible"); };
  }
  function inviteSheet() {
    const el = sheet(`<h3 style="margin:0">🔗 Invite links</h3><div class="sub">One-time links. The person is approved automatically when they open it.</div>
      <button class="btn" id="is" style="margin-top:12px">🏪 Invite a shop owner</button><button class="btn ghost" id="ir" style="margin-top:8px">🛵 Invite a rider</button>`);
    for (const [id, kind, t] of [["is", "shop", "Shop owner link"], ["ir", "rider", "Rider link"]]) el.querySelector("#" + id).onclick = async () => { const j = await api("/api/ad/invite", { kind }); if (j.url) linkSheet(t, "Send this to the person. It works once.", j.url, inviteSheet); };
  }
  async function staffSheet(sid) {
    let d; try { d = await api("/api/mg/shop/" + sid + "/staff"); } catch (e) { toast("Only the shop owner can manage staff"); return; }
    const el = sheet(`<h3 style="margin:0">👥 Staff</h3><div class="sub">Staff can accept orders, mark them ready and manage the menu. They cannot see payouts or change shop settings.</div>
      ${d.staff.map((x) => `<div class="mrow"><div style="flex:1"><b>${h(x.name)}</b><div class="sub">id ${x.id}</div></div><button class="chip" data-rm="${x.id}">Remove</button></div>`).join("") || '<div class="sub" style="padding:10px 0">No staff yet.</div>'}
      <button class="btn" id="inv" style="margin-top:12px">➕ Invite a staff member</button>`);
    el.querySelectorAll("[data-rm]").forEach((b) => b.onclick = async () => { await act("/api/mg/shop/" + sid + "/staff/" + b.dataset.rm + "/remove", {}, "Removed"); staffSheet(sid); });
    el.querySelector("#inv").onclick = async () => { const j = await api("/api/mg/shop/" + sid + "/staff/invite"); if (j.url) linkSheet("Staff invite link", "Send this to your staff member. It works once.", j.url, () => staffSheet(sid)); };
  }
  async function msgsSheet(q) {
    const d = await api("/api/ad/msgs", { q: q || "" });
    const el = sheet(`<h3 style="margin:0">✏️ Bot messages</h3><div class="sub">Change the wording customers, shops and riders see in the bot chat (English and Amharic). Placeholders like {code} must stay.</div>
      <div style="display:flex;gap:8px;margin-top:8px"><input class="field" id="q" style="margin:0" placeholder="Search text or name…" value="${h(q || "")}"><button class="btn" id="go" style="width:auto;padding:0 18px">Find</button></div>
      <div class="sub" style="margin-top:6px">${d.total} messages${d.total > 30 ? " — showing 30, search to narrow" : ""}</div>
      ${d.items.map((m) => `<div class="mrow" data-k="${h(m.key)}"><div style="flex:1;min-width:0"><b style="font-size:13px">${h(m.key)}</b> ${m.edited ? '<span class="pill open">edited</span>' : ""}<div class="sub" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${h(m.en)}</div></div><span class="sub">›</span></div>`).join("")}`);
    el.querySelector("#go").onclick = () => msgsSheet(el.querySelector("#q").value.trim());
    el.querySelector("#q").onkeydown = (e) => { if (e.key === "Enter") el.querySelector("#go").click(); };
    el.querySelectorAll("[data-k]").forEach((r) => r.onclick = () => msgEdit(r.dataset.k, q));
  }
  async function msgEdit(key, q) {
    const m = await api("/api/ad/msg", { key });
    const el = sheet(`<h3 style="margin:0;font-size:15px">${h(key)}</h3><div class="sub">${m.placeholders.length ? "Keep: " + m.placeholders.map((p) => "{" + p + "}").join(" ") : "No placeholders."} HTML tags like &lt;b&gt; are allowed.</div>
      <div class="group">English</div><textarea class="field" id="en" rows="5" maxlength="2000">${h(m.en)}</textarea>
      <div class="group">አማርኛ</div><textarea class="field" id="am" rows="5" maxlength="2000">${h(m.am)}</textarea>
      <button class="btn" id="ok" style="margin-top:12px">Save</button><button class="btn ghost" id="rs" style="margin-top:8px">♻️ Reset to default</button>`);
    withParent(el, () => msgsSheet(q));
    el.querySelector("#ok").onclick = async () => {
      for (const lang of ["en", "am"]) {
        const text = el.querySelector("#" + lang).value.trim();
        if (text === (lang === "en" ? m.en : m.am).trim()) continue;
        const j = await api("/api/ad/msg/save", { key, lang, text });
        if (j.code === "placeholders") { toast((j.missing.length ? "Missing " + j.missing.map((p) => "{" + p + "}").join(" ") : "") + (j.extra.length ? " Unknown " + j.extra.map((p) => "{" + p + "}").join(" ") : "")); return; }
        if (j.code !== "ok") { toast("Could not save"); return; }
      }
      toast("Saved ✅"); msgsSheet(q);
    };
    el.querySelector("#rs").onclick = async () => { await act("/api/ad/msg/reset", { key }, "Reset to default"); msgsSheet(q); };
  }
  async function adMore(body) {
    const t = (await api("/api/ad/dashboard")).todo || {};
    const row = (ico, title, sub, id, n) => `<div class="mi" id="${id}"><div class="ib">${ic(ico, "sm")}</div><div style="flex:1;min-width:0"><b>${title}</b><div class="sub">${sub}</div></div>${n ? `<span class="mnote">${n}</span>` : ""}<span class="go">${ic("chev", "sm")}</span></div>`;
    body.innerHTML = `<div class="group">Operations</div><div class="card" style="padding-top:4px;padding-bottom:4px">${row("ticket", "Tickets", "Customer and rider problems", "go-tix", t.tickets)}${row("bike", "Riders", "Applications and rider list", "go-riders", t.riders)}${row("cash", "Payouts", "Money owed to shops and riders", "go-settle")}${row("star", "Scorecards", "Shop and rider performance, warnings", "go-sc")}</div>
      <div class="group">Growth & pricing</div><div class="card" style="padding-top:4px;padding-bottom:4px">${row("mega", "Announcements", "Message customers, riders or shops", "go-bc")}${row("zone", "Delivery zones & peak pricing", "Surcharges for far areas and busy hours", "go-zn")}${row("star", "Banners", "Promotions on the customer home screen", "go-bn")}</div>
      <div class="group">People & money</div><div class="card" style="padding-top:4px;padding-bottom:4px">${row("user", "Customers", "Search, block, wallet, message", "go-cu")}${row("chart", "Profit report", "Earnings for today, 7 and 30 days", "go-pr")}${row("flag", "Fraud flags", "Reused receipts and suspicious activity", "go-fl", t.flags)}${row("tag", "Promo codes", "Platform and shop discount codes", "go-pc")}</div>
      <div class="group">Automation</div><div class="card" style="padding-top:4px;padding-bottom:4px">${row("check", "Automatic payment check", "Verify Telebirr/CBE receipts by transaction ID", "go-ap")}${row("bell", "Order alerts", "How hard shops are reminded to accept", "go-al")}</div>
      <div class="group">System</div><div class="card" style="padding-top:4px;padding-bottom:4px">${row("history", "Audit log", "Who changed what, and when", "go-au")}${row("msg", "Bot messages", "Edit the wording of bot chat messages", "go-ms")}${row("db", "Backups & exports", "Backup now, CSV files", "go-dt")}${row("crown", "Admins", "Who can use this panel", "go-am")}${row("link", "Invite links", "Pre-approved shop and rider links", "go-iv")}${row("gear", "Settings", "Fees, hours, commission and limits", "go-sett")}</div>`;
    const go = (id, fn) => { const e = $("#" + id); if (e) e.onclick = fn; };
    if (M.me.support) ["go-settle", "go-pr", "go-pc", "go-am", "go-iv", "go-dt", "go-sett", "go-ms", "go-ap", "go-bc"].forEach((x) => { const e = body.querySelector("#" + x); if (e) e.remove(); });
    go("go-bn", bannersSheet);
    go("go-tix", () => { M.from = null; M.adtab = "tix"; render(); }); go("go-riders", () => { M.from = null; M.adtab = "riders"; render(); }); go("go-settle", () => { M.from = null; M.adtab = "settle"; render(); }); go("go-sett", () => { M.from = null; M.adtab = "sett"; render(); });
    go("go-sc", () => scoreSheet(30)); go("go-au", () => auditSheet("", 0)); go("go-bc", broadcastSheet); go("go-zn", zonesSheet); go("go-ap", autoPaySheet); go("go-al", alertSheet);
    go("go-cu", () => customersSheet("")); go("go-pr", () => profitSheet(7)); go("go-fl", flagsSheet); go("go-pc", adPromosSheet); go("go-dt", dataSheet); go("go-ms", () => msgsSheet("")); go("go-am", adminsSheet); go("go-iv", inviteSheet);
  }
  async function adPayouts(body) {
    const st = await api("/api/ad/settle");
    body.innerHTML = `<div class="card"><div class="sub" style="margin-bottom:4px">Money you still owe to shops and riders.</div>${st.rows.map((r) => `<div class="mrow"><div class="th" style="width:42px;height:42px">${ic(r.party === "shop" ? "store" : "bike", "sm")}</div><div style="flex:1"><b>${h(r.name)}</b><div class="sub">${r.party === "shop" ? "Shop" : "Rider"} · ${r.amount} birr</div></div><button class="chip on" data-p="${r.party}:${r.id}:${r.amount}">Mark paid</button></div>`).join("") || `<div class="empty" style="padding:30px 10px"><div class="bigic">${ic("check")}</div>Nothing to pay right now.</div>`}</div>`;
    body.insertAdjacentHTML("afterbegin", `<div style="padding:10px 16px 0"><button class="btn ghost" id="phist">${ic("history", "xs")} Payout history</button></div>`);
    body.querySelector("#phist").onclick = payHistorySheet;
    body.querySelectorAll(".mrow").forEach((r, i) => { const x = st.rows[i]; if (x) { const n = r.querySelector("div[style*='flex:1']"); if (n) { n.style.cursor = "pointer"; n.onclick = () => statementSheet(x.party, x.id); } } });
    body.querySelectorAll("[data-p]").forEach((b) => b.onclick = () => {
      const [party, id, amt] = b.dataset.p.split(":");
      const el = sheet(`<h3 style="margin:0 0 6px">Mark ${amt} birr as paid?</h3><div class="sub">Only after you actually sent the money.</div><div style="display:flex;gap:8px;margin-top:14px"><button class="btn ghost" id="no">Not yet</button><button class="btn" id="yes">Yes, paid</button></div>`);
      el.querySelector("#no").onclick = closeSheet;
      el.querySelector("#yes").onclick = async () => { await act("/api/ad/settle/pay", { party, id: +id }, "Marked paid ✅"); closeSheet(); refresh(); };
    });
  }
  async function adSettings(body) {
    const se = await api("/api/ad/settings");
    body.innerHTML = `<div class="card" style="padding-top:6px;padding-bottom:6px">${se.settings.map((x, i) => `<div class="mrow" data-s="${i}"><div style="flex:1;min-width:0"><b style="font-weight:650">${h(x.key.replace(/_/g, " "))}</b><div class="sub">${h(x.desc)}</div></div><b>${h(String(x.value).slice(0, 16))}</b></div>`).join("")}</div>`;
    body.querySelectorAll("[data-s]").forEach((r) => r.onclick = () => {
      const x = se.settings[+r.dataset.s];
      const el = sheet(`<h3 style="margin:0">${h(x.key.replace(/_/g, " "))}</h3><div class="sub">${h(x.desc)}</div>${field("v", "Value", x.value, x.type === "str" ? "text" : "number")}<button class="btn" id="ok" style="margin-top:14px">Save</button>`);
      el.querySelector("#ok").onclick = async () => { const j = await act("/api/ad/settings/save", { key: x.key, value: val(el, "v") }, "Saved ✅"); if (j.code === "ok") { closeSheet(); refresh(); } };
    });
  }

  // ---------------------------------------------------------------- sign-up (customer-facing, bilingual)
  const AP = {
    en: { shop: "Register your shop", rider: "Become a rider", name: "Shop name", cat: "Category", phone: "Phone number", desc: "Short description", loc: "📍 Use my current location", locok: "📍 Location saved", lic: "📄 Add business license photo (optional)", licok: "📄 License attached",
      send: "Send application", fname: "Full name", veh: "Vehicle", vehs: { Motorbike: "Motorbike", Bicycle: "Bicycle", Car: "Car", Bajaj: "Bajaj" }, sent: "Application sent ✅ We will message you in Telegram.", bad: "Please check", noloc: "Could not get location. Allow location access.", exists: "You already applied.", limit: "Too many shops.", pick: "Choose…" },
    am: { shop: "ሱቅዎን ያስመዝግቡ", rider: "አሽከርካሪ ይሁኑ", name: "የሱቅ ስም", cat: "ምድብ", phone: "ስልክ ቁጥር", desc: "አጭር መግለጫ", loc: "📍 አሁን ያለሁበትን ቦታ ተጠቀም", locok: "📍 ቦታ ተመዝግቧል", lic: "📄 የንግድ ፈቃድ ፎቶ ጨምር (አማራጭ)", licok: "📄 ፈቃድ ተያይዟል",
      send: "ማመልከቻ ላክ", fname: "ሙሉ ስም", veh: "ተሽከርካሪ", vehs: { Motorbike: "ሞተር ሳይክል", Bicycle: "ብስክሌት", Car: "መኪና", Bajaj: "ባጃጅ" }, sent: "ማመልከቻዎ ተልኳል ✅ ውጤቱን በቴሌግራም እናሳውቅዎታለን።", bad: "እባክዎ ያረጋግጡ", noloc: "ቦታ ማግኘት አልተቻለም። የቦታ ፈቃድ ይስጡ።", exists: "አስቀድመው አመልክተዋል።", limit: "ብዙ ሱቆች አሉ።", pick: "ይምረጡ…" }
  };
  Object.assign(AP.en, {
    area: "Area / kebele where you live", phone2: "Second phone (optional)", plate: "Plate number (optional)", em_n: "Emergency contact name", em_p: "Emergency contact phone",
    gu_n: "Guarantor name (optional)", gu_p: "Guarantor phone (optional)", pay: "Payout", pay_none: "Not now", pay_acc: "Account / phone number", docs: "Documents (kept private, only admins see them)",
    d_id_front: "🪪 ID card, front", d_id_back: "🪪 ID card, back", d_selfie: "🤳 Selfie holding your ID", d_license_doc: "📄 Driver license (motorbike/car)",
    d_license: "📄 Business license", d_owner_id: "🪪 Owner ID card", d_storefront: "🏪 Photo of the shop", tin: "TIN (optional)", open: "Opens", close: "Closes", addr: "Address note (street, landmark)",
    agree_r: "I agree to follow the rider rules: honest cash handling, careful delivery, respect for customers.", agree_s: "I agree to the shop rules: accurate menu and prices, preparing orders on time, honest stock.",
    need_docs: "Please add: ", sent_wait: "You are on the waiting list ⏳ We are full right now. Position: #", st_title: "Your application", st_review: "Under review 🔎", st_wait: "On the waiting list ⏳", st_ok: "Approved ✅", st_no: "Not approved",
    st_pos: "Your position: #", st_info: "We need more information:", st_send_info: "I sent it, please review again", st_docs: "Your documents", st_replace: "Tap a document to add or replace it.", reason: "Reason", closed_note: "We are not accepting new applications right now. You can still apply and join the waiting list.", uploaded: "Uploaded ✅", upfail: "Upload failed, try again"
  });
  Object.assign(AP.am, {
    area: "የሚኖሩበት አካባቢ / ቀበሌ", phone2: "ሁለተኛ ስልክ (አማራጭ)", plate: "የሰሌዳ ቁጥር (አማራጭ)", em_n: "የአደጋ ጊዜ ተጠሪ ስም", em_p: "የአደጋ ጊዜ ተጠሪ ስልክ",
    gu_n: "ዋስ ስም (አማራጭ)", gu_p: "ዋስ ስልክ (አማራጭ)", pay: "ክፍያ", pay_none: "አሁን አይሁን", pay_acc: "የሂሳብ / ስልክ ቁጥር", docs: "ሰነዶች (በሚስጥር ይቀመጣሉ፣ አስተዳዳሪዎች ብቻ ያያሉ)",
    d_id_front: "🪪 መታወቂያ፣ ፊት", d_id_back: "🪪 መታወቂያ፣ ጀርባ", d_selfie: "🤳 መታወቂያ ይዘው የተነሱት ፎቶ", d_license_doc: "📄 መንጃ ፈቃድ (ሞተር/መኪና)",
    d_license: "📄 የንግድ ፈቃድ", d_owner_id: "🪪 የባለቤት መታወቂያ", d_storefront: "🏪 የሱቁ ፎቶ", tin: "TIN ቁጥር (አማራጭ)", open: "የሚከፈትበት", close: "የሚዘጋበት", addr: "የአድራሻ ማብራሪያ",
    agree_r: "የአሽከርካሪ ደንቦችን እቀበላለሁ፦ በታማኝነት ገንዘብ አያያዝ፣ ጥንቃቄ ያለው አቀራረብ፣ ደንበኞችን ማክበር።", agree_s: "የሱቅ ደንቦችን እቀበላለሁ፦ ትክክለኛ ምናሌ እና ዋጋ፣ በጊዜ ማዘጋጀት፣ ትክክለኛ ክምችት።",
    need_docs: "እባክዎ ያክሉ፦ ", sent_wait: "በተጠባባቂ ዝርዝር ውስጥ ነዎት ⏳ አሁን ሞልቷል። ቦታዎ፦ #", st_title: "ማመልከቻዎ", st_review: "እየታየ ነው 🔎", st_wait: "በተጠባባቂ ዝርዝር ⏳", st_ok: "ጸድቋል ✅", st_no: "አልተፈቀደም",
    st_pos: "ቦታዎ፦ #", st_info: "ተጨማሪ መረጃ ያስፈልገናል፦", st_send_info: "ልኬያለሁ፣ እንደገና ይመልከቱ", st_docs: "ሰነዶችዎ", st_replace: "ሰነድ ለመጨመር ወይም ለመተካት ይንኩ።", reason: "ምክንያት", closed_note: "አሁን አዲስ ማመልከቻ አንቀበልም። አሁንም አመልክተው በተጠባባቂ ዝርዝር ውስጥ መግባት ይችላሉ።", uploaded: "ተሰቅሏል ✅", upfail: "መስቀል አልተሳካም፣ እንደገና ይሞክሩ"
  });
  const pickFile = (cb) => { const f = document.createElement("input"); f.type = "file"; f.accept = "image/*"; f.onchange = () => { if (f.files[0]) cb(f.files[0]); }; f.click(); };
  // Document buttons: tap to choose a photo; chosen files are uploaded after the form is accepted
  function docButtons(el, A, defs, files) {
    el.querySelectorAll("[data-doc]").forEach((b) => b.onclick = () => pickFile((f) => { files[b.dataset.doc] = f; b.classList.add("on"); b.textContent = "✔ " + A["d_" + b.dataset.doc.replace(/_file_id$/, "")].replace(/^\S+\s/, ""); }));
  }
  const docBtnHtml = (A, defs) => `<div style="display:grid;gap:8px">${defs.map(([k, n]) => `<button class="chip" data-doc="${k}">${A["d_" + n]}</button>`).join("")}</div>`;
  const agreeHtml = (txt) => `<label style="display:flex;gap:10px;align-items:flex-start;margin-top:14px"><input type="checkbox" id="agree" style="width:20px;height:20px;margin-top:2px"><span class="sub" style="font-size:13px">${txt}</span></label>`;
  const payHtml = (A) => `<label class="sub" style="display:block;margin-top:10px">${A.pay}</label><div class="seg" id="pm">${[["", A.pay_none], ["Telebirr", "Telebirr"], ["CBE", "CBE"]].map(([v, t], i) => `<button class="opt ${i ? "" : "on"}" data-v="${v}">${t}</button>`).join("")}</div><div id="pa" style="display:none">${field("pa_v", A.pay_acc, "")}</div>`;
  function bindPay(el) { let pm = ""; el.querySelectorAll("#pm .opt").forEach((b) => b.onclick = () => { pm = b.dataset.v; el.querySelectorAll("#pm .opt").forEach((x) => x.classList.toggle("on", x === b)); el.querySelector("#pa").style.display = pm ? "" : "none"; }); return () => ({ payout_method: pm, payout_account: val(el, "pa_v") }); }
  async function sendDocs(path, files) {
    let bad = 0; busyOn();
    try { for (const [k, f] of Object.entries(files)) { try { const j = await upload(path(k), f); if (j.code !== "ok") bad++; } catch (e) { bad++; } } } finally { busyOff(); }
    return bad;
  }

  window.openApply = async function (kind, done) {
    const A = AP[L] || AP.en, st = await api("/api/apply/state");
    const close = () => { closeSheet(); };
    const note = st.accepting[kind] ? "" : `<div class="card" style="margin:10px 0 0;background:var(--page)">⏳ ${A.closed_note}</div>`;
    const finish = (j) => { close(); toast(j.waiting ? A.sent_wait + j.position : A.sent); if (done) done(); };
    if (kind === "rider") {
      let veh = "Motorbike"; const files = {};
      const el = sheet(`<h3 style="margin:0">🛵 ${A.rider}</h3>${note}${field("n", A.fname, "")}${field("p", A.phone, "", "tel", "0911223344")}${field("p2", A.phone2, "", "tel")}${field("ar", A.area, "")}
        <label class="sub" style="display:block;margin-top:10px">${A.veh}</label><div class="seg" id="veh">${Object.keys(A.vehs).map((v) => `<button class="opt ${v === veh ? "on" : ""}" data-v="${v}">${A.vehs[v]}</button>`).join("")}</div>${field("pl", A.plate, "")}
        ${field("en", A.em_n, "")}${field("ep", A.em_p, "", "tel")}${field("gn", A.gu_n, "")}${field("gp", A.gu_p, "", "tel")}${payHtml(A)}
        <label class="sub" style="display:block;margin-top:14px">${A.docs}</label>${docBtnHtml(A, [["id_front", "id_front"], ["id_back", "id_back"], ["selfie", "selfie"], ["license_doc", "license_doc"]])}
        ${agreeHtml(A.agree_r)}<button class="btn" id="ok" style="margin-top:16px">${A.send}</button>`);
      el.querySelectorAll("#veh .opt").forEach((b) => b.onclick = () => { veh = b.dataset.v; el.querySelectorAll("#veh .opt").forEach((x) => x.classList.toggle("on", x === b)); });
      docButtons(el, A, null, files); const pay = bindPay(el);
      el.querySelector("#ok").onclick = async () => {
        const miss = ["id_front", "id_back", "selfie"].filter((k) => !files[k]);
        if (miss.length) { toast(A.need_docs + miss.map((k) => A["d_" + k].replace(/^\S+\s/, "")).join(", ")); return; }
        const b = el.querySelector("#ok"); b.disabled = true;
        const j = await api("/api/apply/rider", Object.assign({ name: val(el, "n"), phone: val(el, "p"), phone2: val(el, "p2"), area: val(el, "ar"), vehicle: veh, plate: val(el, "pl"), emergency_name: val(el, "en"), emergency_phone: val(el, "ep"), guarantor_name: val(el, "gn"), guarantor_phone: val(el, "gp"), agree: el.querySelector("#agree").checked }, pay()));
        if (j.code !== "ok") { b.disabled = false; toast(j.code === "exists" ? A.exists : A.bad + (j.field ? ": " + j.field : "")); return; }
        const bad = await sendDocs((k) => "/api/apply/rider/doc/" + k, files);
        if (bad) toast(A.upfail); finish(j);
      };
      return;
    }
    let pos = null; const files = {};
    const el = sheet(`<h3 style="margin:0">🏪 ${A.shop}</h3>${note}${field("n", A.name, "")}
      <label class="sub" style="display:block;margin-top:10px">${A.cat}</label><select class="field" id="c"><option value="">${A.pick}</option>${st.categories.map((c) => `<option value="${c.id}">${h(c.name)}</option>`).join("")}</select>
      ${field("p", A.phone, "", "tel", "0911223344")}${field("d", A.desc, "")}${field("ad", A.addr, "")}${field("tin", A.tin, "")}
      <div style="display:flex;gap:10px"><div style="flex:1">${field("ot", A.open, "07:00", "time")}</div><div style="flex:1">${field("ct", A.close, "20:00", "time")}</div></div>${payHtml(A)}
      <div style="display:grid;gap:8px;margin-top:12px"><button class="chip" id="loc">${A.loc}</button></div>
      <label class="sub" style="display:block;margin-top:14px">${A.docs}</label>${docBtnHtml(A, [["license", "license"], ["owner_id", "owner_id"], ["storefront", "storefront"]])}
      ${agreeHtml(A.agree_s)}<button class="btn" id="ok" style="margin-top:16px">${A.send}</button>`);
    el.querySelector("#loc").onclick = async () => {
      try { const p = await getLocation(); pos = { lat: p.latitude, lng: p.longitude }; el.querySelector("#loc").textContent = A.locok; el.querySelector("#loc").classList.add("on"); }
      catch (e) { toast(A.noloc); }
    };
    docButtons(el, A, null, files); const pay = bindPay(el);
    el.querySelector("#ok").onclick = async () => {
      const miss = ["owner_id", "storefront"].filter((k) => !files[k]);
      if (miss.length) { toast(A.need_docs + miss.map((k) => A["d_" + k].replace(/^\S+\s/, "")).join(", ")); return; }
      const b = el.querySelector("#ok"); b.disabled = true;
      const j = await api("/api/apply/shop", Object.assign({ name: val(el, "n"), category: val(el, "c"), phone: val(el, "p"), description: val(el, "d"), address_note: val(el, "ad"), tin: val(el, "tin"), open_time: val(el, "ot"), close_time: val(el, "ct"), lat: pos && pos.lat, lng: pos && pos.lng, agree: el.querySelector("#agree").checked }, pay()));
      if (j.code !== "ok") { b.disabled = false; toast(j.code === "exists" ? A.exists : j.code === "limit" ? A.limit : A.bad + (j.field ? ": " + j.field : "")); return; }
      const bad = await sendDocs((k) => "/api/apply/shop/" + j.id + "/doc/" + k, files);
      if (bad) toast(A.upfail); finish(j);
    };
  };

  // Applicant: status of an existing application, answer admin questions, replace documents
  window.openAppStatus = async function (kind, key, done) {
    const A = AP[L] || AP.en, st = await api("/api/apply/state");
    const v = kind === "rider" ? st.rider_app : st.shops.find((x) => x.id === key);
    if (!v) return;
    const stText = v.status === "active" ? A.st_ok : v.status === "rejected" ? A.st_no : v.waiting ? A.st_wait : A.st_review;
    const docKeys = Object.keys(v.docs), dn = (f) => A["d_" + (kind === "rider" ? f : f.replace(/_file_id$/, ""))] || f;
    const el = sheet(`<h3 style="margin:0">${A.st_title}: ${h(v.name)}</h3><div style="margin:10px 0;font-weight:650">${stText}</div>
      ${v.waiting ? `<div class="sub">${A.st_pos}${v.position}</div>` : ""}
      ${v.note ? `<div class="card" style="margin:10px 0">${A.reason}: ${h(v.note)}</div>` : ""}
      ${v.info_req ? `<div class="card" style="margin:10px 0"><b>${A.st_info}</b><div style="margin-top:6px">${h(v.info_req)}</div></div>` : ""}
      ${v.status === "pending" ? `<label class="sub" style="display:block;margin-top:10px">${A.st_docs}</label><div class="sub">${A.st_replace}</div><div style="display:grid;gap:8px;margin-top:8px">${docKeys.map((f) => `<button class="chip ${v.docs[f] ? "on" : ""}" data-up="${f}">${v.docs[f] ? "✔ " : ""}${dn(f)}</button>`).join("")}</div>
      ${v.info_req ? `<button class="btn" id="rs" style="margin-top:14px">${A.st_send_info}</button>` : ""}` : ""}`);
    el.querySelectorAll("[data-up]").forEach((b) => b.onclick = () => pickFile(async (f) => {
      const path = kind === "rider" ? "/api/apply/rider/doc/" + b.dataset.up : "/api/apply/shop/" + key + "/doc/" + b.dataset.up.replace(/_file_id$/, "");
      const j = await upload(path, f); if (j.code === "ok") { b.classList.add("on"); b.textContent = "✔ " + dn(b.dataset.up); toast(A.uploaded); } else toast(A.upfail);
    }));
    const rs = el.querySelector("#rs"); if (rs) rs.onclick = async () => { await api(`/api/apply/${kind}/${key}/resubmit`); closeSheet(); toast("✅"); if (done) done(); };
  };

  // ---------------------------------------------------------------- rider
  const RPATH = "/api/rd/";
  async function riderJobs(body) {
    const d = await api(RPATH + "home"), r = d.rider;
    const items = (o) => o.items.length ? `<div style="margin:6px 0">${o.items.map(h).join(" · ")}</div>` : "";
    const offer = (o) => `<div class="card mord new"><div style="display:flex;justify-content:space-between"><b>🔔 New delivery</b><b style="color:var(--ok)">+${o.earn} birr</b></div>
      <div style="margin-top:6px">🏪 <b>${h(o.shop)}</b> ${o.shop_note ? `<span class="sub">${h(o.shop_note)}</span>` : ""}</div><div>📍 ${h(o.landmark || "see map")} · ${o.km} km</div>${o.prep ? `<div class="sub">Ready in ~${o.prep} min</div>` : ""}
      <div style="display:flex;gap:8px;margin-top:10px"><button class="btn" data-acc="${o.id}">✅ Accept</button><button class="btn ghost" data-dec="${o.id}">❌ Decline</button></div></div>`;
    const job = (o) => `<div class="card mord"><div style="display:flex;justify-content:space-between"><b>${o.picked ? "🛵" : "🏪"} #${h(o.code)}</b><b style="color:var(--ok)">+${o.earn} birr</b></div><div class="rstep"><i class="${o.picked ? "done" : "on"}"></i><i class="${o.picked ? "on" : ""}"></i><i></i></div><div class="sub" style="display:flex;justify-content:space-between"><span>${o.picked ? "Picked up" : "Pick up"} → ${o.picked ? "Drop off" : "Drop off"}</span><span>${o.picked ? "Step 2 of 2" : "Step 1 of 2"}</span></div><div class="sub" style="margin-top:6px">${h(o.label)}${o.prep ? ` · ready in ~${o.prep} min` : ""}</div>
      ${o.picked ? `<div style="margin-top:8px">📍 <b>${h(o.landmark || "see map")}</b> · ${o.km} km</div><div>👤 ${h(o.customer)} ${o.phone ? `· <a href="tel:${h(o.phone)}">📞 ${h(o.phone)}</a>` : ""}</div>${o.note ? `<div class="sub">📝 ${h(o.note)}</div>` : ""}`
        : `<div style="margin-top:8px">🏪 <b>${h(o.shop)}</b> ${o.shop_note ? `<span class="sub">${h(o.shop_note)}</span>` : ""} ${o.shop_phone ? `· <a href="tel:${h(o.shop_phone)}">📞</a>` : ""}</div>${items(o)}<div class="sub">Drop-off: ${h(o.landmark || "see map")} · ${o.km} km</div>`}
      ${o.balance_due && !o.picked ? `<div class="pill warn" style="margin-top:6px">Customer still has to pay the balance — wait for READY</div>` : ""}
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
        ${(o.picked ? o.drop_map : o.shop_map) ? `<a class="chip on" style="text-decoration:none" target="_blank" href="${h(o.picked ? o.drop_map : o.shop_map)}">🧭 Navigate</a>` : ""}
        <button class="chip" data-chat="${o.id}:${h(o.code)}">💬 Customer</button><button class="chip" data-issue="${o.id}">⚠️ Issue</button>${o.can_drop ? `<button class="chip" data-drop="${o.id}">↩️ Can't deliver</button>` : ""}</div>
      ${o.picked ? `<button class="btn" style="margin-top:10px" data-done="${o.id}">✅ Delivered — enter PIN</button>` : `<button class="btn" style="margin-top:10px" data-pick="${o.id}">🚚 Picked up</button>`}</div>`;
    const locWarn = r.online && !r.loc_known ? `<div class="pill warn" style="display:block;margin-top:8px;border-radius:var(--r-s);padding:8px 10px;font-weight:600">📍 We don't know where you are. Open the bot chat and share your <b>Live Location</b> (📎 → Location) to get offers.<br><button class="chip" id="tochat" style="margin-top:6px">Open bot chat</button></div>` : "";
    body.innerHTML = `<div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><div><b>${h(r.name)}</b><div class="sub">${r.status === "suspended" ? "⛔ Account suspended" : r.online ? "🟢 Online — receiving offers" : "⚪ Offline"}</div></div>
        <div style="text-align:right"><div class="sub">Online</div>${sw("ron", r.online)}</div></div>${locWarn}
      <div class="stats"><div><b>${d.today.amt}</b><span>birr today</span></div><div><b>${d.today.n}</b><span>deliveries</span></div><div><b>${d.owed}</b><span>to be paid</span></div></div></div>
      ${d.offers.length ? `<div class="group">New offers</div>${d.offers.map(offer).join("")}` : ""}
      <div class="group">My deliveries (${d.active.length})</div>
      ${d.active.length ? d.active.map(job).join("") : `<div class="empty"><div class="bigic">${ic("bike")}</div>${r.online ? "Waiting for orders. Offers pop up here and in the bot chat." : "Go online to receive delivery offers."}</div>`}`;
    bindSw(body);
    $("#ron").onclick = async () => { const on = $("#ron").dataset.on === "1"; const j = await act(RPATH + "online", { online: !on }, !on ? "You are online" : "You are offline"); refresh(); };
    const tc = $("#tochat"); if (tc) tc.onclick = () => { try { tg.close(); } catch (e) { window.open("https://t.me/" + S.boot.bot); } };
    body.querySelectorAll("[data-acc]").forEach((b) => b.onclick = async () => {
      b.disabled = true; const j = await api(RPATH + "offer/" + b.dataset.acc + "/accept");
      toast(j.code === "ok" ? "It's yours ✅" : j.code === "taken" ? "Taken by another rider" : j.code === "busy" ? "Finish your current delivery first" : "Not available"); haptic("medium"); refresh();
    });
    body.querySelectorAll("[data-dec]").forEach((b) => b.onclick = async () => { await api(RPATH + "offer/" + b.dataset.dec + "/decline"); refresh(); });
    body.querySelectorAll("[data-pick]").forEach((b) => b.onclick = async () => {
      const j = await api(RPATH + "order/" + b.dataset.pick + "/pickup");
      toast(j.code === "ok" ? "Picked up ✅ Keep live location on" : j.code === "balance" ? "Customer hasn't paid the balance yet" : "Cannot pick up now"); haptic("medium"); refresh();
    });
    body.querySelectorAll("[data-drop]").forEach((b) => b.onclick = () => {
      const el = sheet(`<h3 style="margin:0 0 6px">Can't deliver this order?</h3><div class="sub">It goes back to other riders. Please only do this early.</div><div style="display:flex;gap:8px;margin-top:14px"><button class="btn ghost" id="no">Keep it</button><button class="btn" id="yes" style="background:var(--bad)">Release</button></div>`);
      el.querySelector("#no").onclick = closeSheet;
      el.querySelector("#yes").onclick = async () => { const j = await api(RPATH + "order/" + b.dataset.drop + "/drop"); toast(j.code === "ok" ? "Released" : "Cannot release now"); closeSheet(); refresh(); };
    });
    body.querySelectorAll("[data-issue]").forEach((b) => b.onclick = () => {
      const el = sheet(`<h3 style="margin:0">Report a problem</h3>${field("t", "What happened? (customer not answering, wrong address, shop delay…)", "")}<button class="btn" id="ok" style="margin-top:14px">Send to support</button>`);
      el.querySelector("#ok").onclick = async () => { const j = await act(RPATH + "order/" + b.dataset.issue + "/issue", { text: val(el, "t") }, "Sent to support ✅"); if (j.code === "ok") closeSheet(); };
    });
    body.querySelectorAll("[data-done]").forEach((b) => b.onclick = () => {
      const el = sheet(`<h3 style="margin:0 0 4px">Delivery PIN</h3><div class="sub">Ask the customer for their 4-digit PIN.</div><input class="field" id="pin" inputmode="numeric" maxlength="6" autocomplete="off" style="font-size:28px;letter-spacing:10px;text-align:center;margin-top:12px"><div class="sub" id="pinmsg" style="margin-top:6px;min-height:18px"></div><button class="btn" id="ok" style="margin-top:10px">Confirm delivery</button>`);
      const pin = el.querySelector("#pin"); setTimeout(() => pin.focus(), 150);
      el.querySelector("#ok").onclick = async () => {
        const j = await api(RPATH + "order/" + b.dataset.done + "/deliver", { pin: pin.value });
        if (j.code === "ok") { closeSheet(); haptic("medium"); toast("Delivered! You earned " + j.earned + " birr 🎉"); refresh(); }
        else if (j.code === "wrong_pin") { el.querySelector("#pinmsg").innerHTML = `<span style="color:var(--bad)">Wrong PIN — ${j.left} tries left</span>`; pin.value = ""; }
        else if (j.code === "locked") { el.querySelector("#pinmsg").innerHTML = `<span style="color:var(--bad)">Too many wrong tries. Support has been notified.</span>`; }
        else { toast("Cannot complete now"); closeSheet(); refresh(); }
      };
    });
    body.querySelectorAll("[data-chat]").forEach((b) => b.onclick = () => riderChat(...b.dataset.chat.split(":")));
    every(8000, refresh);
  }
  function riderChat(oid, code) {
    const el = sheet(`<h3 style="margin:0 0 4px">💬 Customer · #${h(code)}</h3><div class="chatbox" id="cbox"></div>
      <div style="display:flex;gap:8px;margin-top:6px"><input class="field" id="cin" maxlength="500" placeholder="Message to customer…" style="margin:0"><button class="btn" id="csend" style="width:auto;padding:0 18px">Send</button></div>
      <div class="sub" style="margin-top:6px">The customer replies in Telegram; replies show here.</div>`);
    const load = async () => {
      if (!document.body.contains(el)) { clearInterval(t); return; }
      const r = await api(RPATH + "order/" + oid + "/chat"), box = el.querySelector("#cbox");
      const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
      box.innerHTML = r.messages.length ? r.messages.map((m) => `<div class="bub ${m.mine ? "me" : ""}">${h(m.text)}<small>${h(m.time)}</small></div>`).join("") : `<div class="sub">No messages yet.</div>`;
      if (stick) box.scrollTop = box.scrollHeight;
    };
    let sending = false;
    const send = async () => {
      const i = el.querySelector("#cin"), text = i.value.trim(); if (!text || sending) return; sending = true; i.value = "";
      try { const j = await api(RPATH + "order/" + oid + "/chat/send", { text }); if (j.code !== "ok") { toast("Chat is closed"); } }
      catch (e) { toast("Could not send. Check your internet."); i.value = text; }
      sending = false; load();
    };
    el.querySelector("#csend").onclick = send; el.querySelector("#cin").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); send(); } };
    load().then(() => { const b = el.querySelector("#cbox"); b.scrollTop = b.scrollHeight; }); const t = setInterval(load, 5000);
  }
  async function riderEarn(body) {
    const [d, e] = await Promise.all([api(RPATH + "home"), api("/api/rd/earnings")]), r = d.rider;
    const per = (t, lbl) => `<div><b>${t.total}</b><span>${lbl}${t.tips ? " · " + t.tips + " tips" : ""}</span></div>`;
    body.innerHTML = `<div class="card"><div class="stats">${per(e.today, "birr today")}${per(e.week, "birr, 7 days")}${per(e.month, "birr, 30 days")}</div>
      <div class="stats" style="margin-top:10px"><div><b>${d.owed}</b><span>waiting for payout</span></div><div><b>${e.week.n}</b><span>deliveries, 7 days</span></div><div><b>${r.delivered}</b><span>total delivered</span></div></div>
      <div class="sub" style="margin-top:10px">⭐ Rating: <b>${r.rating || "–"}</b> (${r.rating_count}) · 📈 Performance score: <b>${r.score}/100</b></div></div>
      ${d.reviews && d.reviews.length ? `<div class="group">Customer reviews</div><div class="card" style="padding:4px 14px">${d.reviews.map((x) => `<div class="rv"><span class="st5">${"★".repeat(x.stars)}${"☆".repeat(5 - x.stars)}</span> <b style="font-size:13px">${h(x.who)}</b> <span class="sub">· ${h(x.date)}</span>${x.comment ? `<div style="margin-top:3px">${h(x.comment)}</div>` : ""}</div>`).join("")}</div>` : ""}
      ${e.daily.length ? `<div class="group">Day by day</div><div class="card" style="padding:4px 14px">${e.daily.map((x) => `<div class="mrow"><div style="flex:1"><b>${h(x.date)}</b><div class="sub">${x.n} deliver${x.n === 1 ? "y" : "ies"}${x.tips ? " · " + x.tips + " tips" : ""}</div></div><b style="color:var(--ok)">+${x.total}</b></div>`).join("")}</div>` : ""}
      ${e.payouts.length ? `<div class="group">Payouts received</div><div class="card" style="padding:4px 14px">${e.payouts.map((x) => `<div class="mrow"><div style="flex:1"><b>${x.amount} birr</b><div class="sub">${h(x.at)}${x.note ? " · " + h(x.note) : ""}</div></div></div>`).join("")}</div>` : ""}
      <div class="group">Recent deliveries</div><div class="card" style="padding:4px 14px">${d.history.map((x) => `<div class="mrow"><div style="flex:1"><b>#${h(x.code)}</b> · ${h(x.shop)}<div class="sub">${h(x.at)}</div></div><b style="color:var(--ok)">+${x.earn}</b></div>`).join("") || `<div class="sub" style="padding:10px 0">No deliveries yet.</div>`}</div>
      <div class="sub" style="margin:0 16px">Payouts are sent by the admin and marked as paid; your "waiting for payout" balance then resets.</div>`;
  }
})();
