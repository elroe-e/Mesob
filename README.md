# Mesob Delivery

Multi-shop Telegram delivery bot: customers (Amharic/English), shop owners & staff, riders, admins.
Flask webhook + SQLite. Customer screens are bilingual; shop/rider/admin panels are English.

## Features
**Customer**: categories & shops, menus with sections/variants/photos, live stock ("only 3 left"), fasting-food filter,
search, favorites, cart with item notes (e.g. cake message), checkout (location, landmark, phone, ASAP or scheduled slot),
promo codes, first-order discount, wallet, loyalty points, tip, screenshot payment, deposit + balance for custom orders,
live order status, rider live-location map, delivery PIN, chat with rider, cancel before shop accepts (auto refund to wallet),
reorder, yearly reminders, ratings, problem reports, referral link (both sides get credit after first delivery), shop share links.

**Shop**: register (admin approves) or invited by admin; accept/reject with prep time, mark ready, busy mode/pause, open/close,
menu management (sections, items, variants, photos, stock none/count/daily, fasting, hours, lead time, deposit %),
min order, daily limit, reports, staff invites, payout info.

**Rider**: register/approval or invite, online/offline, offers (nearest first, then broadcast), pickup, PIN delivery, earnings,
performance score, issue reports, release an order.

**Admin**: dashboard, payment approvals (duplicate-screenshot flag), orders (assign rider, cancel+refund, force deliver),
shops (approve, commission %, feature, shop of the day), riders, customers (block, wallet adjust, message), tickets (reply/refund),
promos, broadcast, weekly settlements (who you owe), profit report, every fee/rule editable in Settings, edit any bot message,
flags, DB backup + CSV exports, add admins.

**Automation** (`/cron/<secret>` every minute): unpaid timeout, repeated shop alerts + auto-cancel, offer expiry and re-dispatch,
no-rider alert, late-order alert, yearly reminders 09:00, nightly report 22:00, DB backup 02:00 (sent to admins).

## Mini App (visual ordering)
A full-screen shop experience inside Telegram, served by the same Flask app at `/app`: shop list with logos, menu cards with photos,
item sheet (sizes, note), quick +/- steppers, cart, checkout (GPS location, ASAP or scheduled slot, promo, wallet, points, tip),
live order tracker with PIN and rider, reorder, ratings, wallet and invite link. Amharic/English toggle, follows Telegram dark/light theme.
- Needs `BASE_URL` to be `https://...`. After updating, reload the web app and open `/setup/<CRON_SECRET>` once: it adds the
  "🛍 Order" menu button next to the chat box. The main menu also gets an "Open the app" button.
- Security: every API call is verified with Telegram's signed `initData`; photos are proxied from Telegram and cached in `data/photos`.
- The screenshot payment step still happens in the bot chat (the app sends you there).
- Tests: `python tests/test_miniapp.py`. Visual check (needs Chrome + Pillow): `python tests/shots_server.py &` then `node tests/shots.mjs`.

## Money model (defaults, all editable in Admin > Settings)
Delivery = 30 birr + 10 birr/km (road distance = straight line x 1.3). Commission 15% of food subtotal (per-shop override).
Rider gets 70% of the delivery fee + 100% of tips. Customers pay you; Admin > Settlements shows what you owe each shop/rider.

## Setup (PythonAnywhere)
1. Create a bot with @BotFather, copy the token. Get your Telegram ID from @userinfobot (or the bot's /id).
2. Upload this folder, then in a Bash console: `pip install --user -r requirements.txt`
3. Copy `.env.example` to `.env` and fill it in (BOT_TOKEN, BOT_USERNAME, ADMIN_IDS, secrets, BASE_URL).
   Set `ENABLE_BG_THREAD=0` on PythonAnywhere.
4. Web tab: new Flask app, WSGI file: `from wsgi import app`. Reload.
5. Open `https://YOURNAME.pythonanywhere.com/setup/<CRON_SECRET>` once. It sets the webhook and commands.
6. On cron-job.org create a job: `https://YOURNAME.pythonanywhere.com/cron/<CRON_SECRET>` every 1 minute.
7. In the bot: /admin. Edit payment info in Settings (payment_info). Invite your first shop (Admin > Shops > Invite).

Test locally: `python tests/test_flow.py && python tests/test_edges.py && python tests/test_app.py`

## Notes
- Cash on delivery, Telebirr API auto-payment and group/gift orders are not included (planned later phases).
- To move from SQLite to MySQL, replace `bot/db.py` (all SQL goes through it).
- Amharic text can be refined from Admin > Messages without redeploying.

## Update notes — Mini App round 2

- **Automatic database upgrade.** On start the bot adds new columns (e.g. `items.old_price`) to your existing database. Your orders, shops and customers are kept. Always unzip with `-x "deliverybot/data/*"` so your live database is never overwritten.
- **Menu redesign.** Two-column photo grid, Popular as a scrolling row (not repeated below), slim floating back / favorite / share buttons, compact cart pill.
- **Sale prices.** Shop panel → Menu → item → "🏷 Old price (sale)". The old price shows crossed out with a −% badge. Set 0 to remove.
- **Payment screenshot inside the app.** Order screen → "Upload payment screenshot". The photo is resized on the phone, checked on the server, and sent to admins for approval as before.
- **Favorites.** Tap ♡ on a shop; the "♥ Favorites" chip on Home lists them.
- **Chat with rider inside the app.** Appears once a rider is assigned. The rider reads it in the bot chat and replies with the ↩️ Reply button; replies appear in the app within a few seconds.
- **Slimmer chat menu.** 🛍 Open the app / 📦 My orders / 🆘 Help / ⋯ More. Shop, rider and admin buttons show only for those roles.

Update steps: upload the zip → `cd ~ && unzip -o deliverybot.zip -x "deliverybot/data/*"` → Web tab → Reload → open `/setup/<CRON_SECRET>` once more.

## Update notes — Mini App round 3 (shop panel + admin panel inside the app)

A **🛠 Manage** tab appears in the app only for shop owners/staff and admins.
- **Shop owner:** live orders (Accept with prep time / Reject with reason / Mark ready, refreshes every 10 s), open/close switch, busy mode, menu editing (add items and sections, price, sale price, photo from the phone camera, stock, fasting, hide/show, delete), shop settings (name, hours, phone, location, payout info, logo, deposit/scheduling), sales reports.
- **Admin:** overview, payment screenshots with Approve/Reject, all orders (assign rider, cancel + refund), shop and rider approvals/suspension/commission/featured, payouts to settle, platform settings.
- Still in the bot chat (by design): notifications, rider live location, tickets, broadcasts, staff invites, backups/CSV.
- All panel actions are checked on the server against the Telegram user — a customer cannot call them even by guessing URLs.
- Files: `bot/miniapp_manage.py` (API), `bot/web/manage.js` (screens). Tests: `tests/test_manage.py`.

## Update notes — Mini App round 4 (rider screens)

Riders get a **🛵 Rider** section under the 🛠 Manage tab (shown only to approved riders).
- Online/offline switch, today's earnings, amount waiting for payout.
- New delivery offers with Accept / Decline (the bot chat offers still work too; whichever is used first wins).
- Active deliveries: Navigate (opens maps), call the customer or shop, Picked up, Delivered with the customer's PIN (5 wrong tries lock it and alert admins), message the customer, report an issue, release an order before pickup.
- Earnings tab: rating, performance score, last 15 deliveries.
- **Live location must still be shared in the bot chat** (Telegram does not allow it inside Mini Apps). Going online from the app sends the instructions to the rider's chat.
- Files: `bot/miniapp_rider.py` (API), rider screens in `bot/web/manage.js`. Tests: `tests/test_rider.py`.

Update tip: after `unzip`, check `ls ~/deliverybot/bot/web` shows `manage.js`, then Reload on the Web tab.

## Update — round 5 (tickets, announcements, in-app sign-up)
- Admin panel in the app now has a **Tickets** tab (reply, refund to wallet, close) and **More → New announcement** (everyone / customers / riders / shop owners, with "send test to me").
- Customers can **register a shop** or **become a rider** from the Wallet tab; admins approve in the app or the bot.
- Fixed: "Set location" in shop settings.
- DB: new `broadcasts` table is created automatically. No settings change needed.
- Update: unzip over the old folder with `-x "deliverybot/data/*"`, press **Reload** on the Web tab, open `/setup/<CRON_SECRET>`.

## Update — round 6 (fees, shop promos, speed)
- **Delivery zones + peak pricing:** Admin → More → "Delivery zones & peak pricing". A zone is a circle (centre + radius) with a surcharge or a flat fee; the smallest matching zone wins. Peak pricing multiplies the fee in two daily windows (off while the multiplier is 1.0). Customers see a note at checkout.
- **Shop promo codes:** Shop → Shop tab → Promo codes. Percent (max 50), birr off (max 500) or free delivery. The discount is taken off that shop's payout, not the platform's.
- **Speed:** database indexes and pragmas, gzip, fewer database writes per request, parallel app startup, 20 s cache for the home list, polling pauses when the app is in the background.
- DB changes are automatic (new `zones` table, indexes, new settings). Update steps are the same as before.

## Update — round 7 (back navigation)
- Every pop-up now has a **✕** (and nested ones a **‹ Back**). Telegram's top-left back arrow closes the pop-up first, or returns to the parent pop-up.
- Inside Manage, the back arrow goes to the panel's first tab (Overview / Orders / Deliveries), and returns to the Shops list after "Open panel".
- Loading placeholders follow the dark theme; errors now show a short reason.

## Round 8 — UI polish
- New design system: SVG icon set, tokens, sticky action bars, pill nav indicator, grouped menu rows, status chips.
- Customer screens redesigned: home, cart, checkout (4 steps), orders, order detail, profile/wallet.
- Shop/Admin/Rider panels: new shell (top bar + Switch sheet, bottom nav with badges), Admin "More" menu (Tickets, Riders, Payouts, Announcements, Zones, Settings), rider step indicator.
- Back/close works on every sheet and sub-page; ticket-open errors now show details.

## Round 9 — automatic payment check, reviews, stronger order alerts
- **Automatic payment check** (Admin → More → Automatic payment check). OFF by default; the switch turns it on/off at any time, off = screenshots and manual review only.
  Customers paste a Telebirr/CBE transaction ID or receipt link; the bot reads the receipt page and approves only if the amount is enough,
  the receiver matches `auto_pay_receivers`, the payment is completed, recent, and the ID was never used before. Anything unclear (page unreadable, blocked, above `auto_pay_max`) goes to the normal manual review list with the ID shown. Reused IDs are flagged. Max 6 tries per 30 min per customer.
  Use the **Test a receipt** box with a real ID to see exactly what the bot can read. Receipt page URLs are editable settings (`receipt_url_telebirr`, `receipt_url_cbe`).
  CBE receipts are PDFs: `pip install --user pypdf` on PythonAnywhere. Free PythonAnywhere accounts can only reach whitelisted sites, so the check falls back to manual review there; a paid plan / VPS is needed, and Ethio telecom may block some foreign IPs.
- **Reviews**: separate stars + comment for shop and rider; customers see a shop's reviews (tap the ★ rating); shops see theirs; riders see theirs in Earnings; admin can hide a review; ≤2★ alerts the admin (and shop owner) immediately.
- **Order alerts**: levels Gentle / Normal / Aggressive / Maximum (platform setting + per-shop override in Shop tab). Aggressive = every-minute urgent reminders with a countdown, old reminder is deleted, rider offers get a "expires in N s" nudge; Maximum = two pings per reminder and earlier admin warning. A shop ignoring `shop_escalate_after` reminders is reported to the admin with its phone number. Needs the 1-minute cron job.

## Round 10 — Mini App parity with the bot buttons
- Customer: **Report a problem** (kind, text, optional photo → ticket + admin alert, max 3/day/order), **Where is my rider** (embedded map + open in Maps while the order is on the way), **Remind me next year**.
- Admin → More: **Customers** (search, profile, block/unblock, wallet adjust, message), **Profit report**, **Fraud flags**, **Promo codes** (platform + shop codes), **Backups & exports** (sent to your Telegram chat), **Admins**, **Invite links** (shop / rider, one-time).
- Shop tab: **Staff** (owner/admin only: invite link, remove).
- Still bot-only (rarely needed): editing bot message texts, cart "quick" shortcuts.
- Tests: `python tests/test_more.py`.

## Round 11 — bot message editor in the app
- Admin → More → System → **Bot messages**: search any bot message, edit English / Amharic text, reset to default. Placeholders such as {code} must be kept (checked on save). Changes apply to the bot chat immediately.

## Round 12 — live-readiness QA
New simulations in `tests/` (run each with `python3 tests/<name>.py`):
- `sim_lifecycle` 40 full order lifecycles with ledger checks; `sim_chaos` races (double deliver, double tap, promo, wallet, cron time-travel);
  `sim_abuse` ~24k garbage requests across every API route and role + permission matrix; `sim_load` 150 concurrent customers; `sim_xss` hostile names in messages.
Fixed: double-booking on concurrent status changes (atomic `orders.claim`), promo max-uses race, wallet race 500, double-tap duplicate orders,
non-object JSON bodies and bad cart inputs returning 500, unescaped shop/referral names in Telegram messages.

## Round 13 — admin power tools (batch 1)
- Overview: **control room** (live counts, stuck-order detection, emergency "pause ordering" switch) and **order search**.
- Order sheet → **Admin tools**: move status, take rider off and re-dispatch, refund to wallet, add note, full timeline + money booked. A reason is required and everything is audited.
- More → **Audit log** (every admin action is recorded automatically), **Scorecards** (shops/riders, warnings, one-tap suspend), Payouts → **statement** per party and **payout history**.
- Code: `bot/miniapp_power.py`; tests: `tests/test_power.py`.

## Round 14 — admin power tools (batch 2)
- **Banners** (More → Banners): promotions on the customer home screen, open a shop or an https link, optional end date.
- **Broadcasts**: new segments (inactive 30+ days, top 20 customers, never ordered, customers of one shop) and **scheduling** (cancel any time before it is sent; sent by the cron tick).
- **Fraud scan** (nightly + "Run scan" in Fraud flags): shared phone numbers, refund abuse, promo hopping, order bursts.
- **Admin roles**: *Support* admins can handle orders, payments, tickets, riders but not money/settings/admins/backups; they use the Mini App (bot-chat admin menu is Full admins only).
- **Backups & restore** (More → Backups): list, back up now, restore (type RESTORE; safety copy is made first; file is integrity-checked).
- Tickets: "Open order" button. Code: `bot/services/broadcasts.py`, `fraud.py`, `bot/miniapp_ops.py`; tests `tests/test_ops.py`.
- Already existed and unchanged: delivery zones + peak pricing, featured shop, ticket refunds.

## Round 15 — Manage navigation fixes
- Auto-refresh no longer rebuilds the whole screen (it used to blank the menus with a skeleton every 10–15 s and jump to the top). Now only the page body updates in place, keeping scroll and the old content until new data arrives (`refresh()`/`fill()` in `manage.js`).
- A failed page load shows "Could not load this page — Try again" instead of a blank screen.
- Manage opens on the last panel you used (first time: Admin, then Shop, then Rider) instead of always the shop panel.
- Closing "Admin tools" returns to the order sheet.
- Back from a sub-page (Tickets, Riders, Payouts) now returns to the screen it was opened from (Overview or More), not always More.

## Round 16 — optimization pass 1
- **Settings cache** (3 s TTL, cleared on every change/restore): removed dozens of repeated queries per screen.
- **Indexes** (created after migrations, safe on existing databases): orders by rider/date/code/shop+status, ratings, ledger/payments by order, users by activity.
- **Batched queries**: scorecards, admin riders, shop panel, rider home, my orders (prefetch of order lines / ratings; per-request cache for repeated user/shop reads).
- **Notifications in the background** (`notify.push`, `notify.push_photo`): a slow Telegram no longer blocks the web worker; one lane per user keeps order. Calls that need the message id (`to_user`) stay synchronous. Set `NOTIFY_SYNC=1` to turn background sending off.
- **Shorter timeouts**: Telegram 5 s connect / 10 s read, receipt pages 6 s.
- **Staff code on demand**: `manage.js` (~29 KB gz) is only downloaded for admins, riders, shop owners/staff, or when someone taps "Apply"; customers also skip one request at startup. Bootstrap returns `staff`.
- Profile any time with `python3 tests/prof2.py`; tests in `tests/test_perf.py`.

## Round 17: Website version
The Mini App now also runs in a normal browser at `https://<your-site>/app` (share a shop with `/app?shop=ID`).
- Login: Telegram Login Widget -> `/api/web/login` verifies Telegram's hash -> 30-day signed session token (`bot/miniapp_web.py`), sent in the same `X-Init-Data` header. Inside Telegram nothing changes.
- One-time setup: in @BotFather send `/setdomain`, pick the bot, enter `Nifagi.pythonanywhere.com`. `BOT_USERNAME` must be set correctly.
- Order updates still arrive in the customer's Telegram chat (the widget asks for permission to message them).
- Test: `tests/test_web.py` (16 checks).

## Round 18: Delete shop / remove rider
Admin > Shops > 🗑 Delete, Admin > Riders > 🗑 Remove (full admins only; support role is blocked). The admin must type the exact name. Blocked while there are active orders or an unsettled balance.
- Shop with no orders: erased completely. Shop with past orders: archived (status `removed`, hidden everywhere) so receipts and statements stay correct. Staff, favourites, carts, promos and banners for it are cleaned up. The owner can apply again.
- Rider: row and pending offers deleted; the person can apply again as a new rider.
- Test: `tests/test_delete.py` (40 checks).

## Round 19: Applications, waiting list, menu tools
- **Rider application**: area, second phone, plate, emergency contact (required), guarantor, payout (Telebirr/CBE), rules agreement, ID front/back + selfie (required), driver license. **Shop application**: owner ID + shop photo (required), license, TIN, hours, address, payout, agreement.
- Documents are stored as Telegram file ids that are never returned by any API. Admins view them only through `/api/ad/doc/...` (full admins, audited, `no-store`). Support role cannot.
- **Waiting list**: Admin > Shops / Riders top card: Accepting switch, Limit (cap on active), Waiting list (take in the first N; they get a message). When closed or capped, new applicants are stored with `waitlisted_at` and shown their position; admins are not alerted until they are taken in. The bot-chat registration follows the same rule.
- **Review sheet** (📋 Review): details, documents, Approve, Ask for info (applicant sees it, answers via Wallet > application row, then "I sent it"), Put on waiting list, Reject with reason.
- **Menu tools**: "Paste a whole menu" (preview, then add; lines like `Tea 20`, `Burger - 250 birr`, `Drinks:` starts a section; duplicates skipped) and "Copy" on an item (keeps photo, price, variants; resets stock).
- Settings added: accept_riders, accept_shops, rider_cap, shop_cap. Tests: test_apply (77), test_menu (38).

Fix (Round 19b): the bot's "Become a rider / Register shop" buttons now open the full application in the Mini App (`/app?apply=rider|shop`, auto-opens the form). The old chat flow remains only for admin invite links (pre-approved) and as `rg:shop_chat` / `rg:rider_chat`.

## Round 20: One menu (Mini App only)
With an https `BASE_URL`, the bot home is a single **Open the app** button; staff (admin, support, shop owner/staff, active rider) also get **🛠 Manage** (`/app?go=manage`). Shop share links (`/start shop_ID`) open that shop in the app. The command list is now /start, /lang, /help, /id. All alert/action buttons for shops, riders and admins (accept, ready, approve, etc.) and the old chat callbacks are unchanged, so old messages keep working. Without https the old chat menu still shows (dev/tests). Test: `tests/test_botmenu.py` (21).

## Round 21: Public pages, saved places, ETA, rider earnings
- **Public site** (no login, server-rendered, shareable): `/shops` (with category tabs), `/s/<id>` (menu + prices, Open Graph tags), `/robots.txt`, `/sitemap.xml`; `/` redirects to `/shops`. "Order" buttons go to `/app` (website login). Code: `bot/public.py`.
- **Saved places** (max 5, bilingual): chips at checkout, "Save this place", hold a chip to remove. `/api/places*`, also returned by `/api/quote`.
- **ETA**: order detail carries `track` (rider km + rough minutes by vehicle, only while on the way and location < 15 min old); shown above the existing live map.
- **Rider earnings**: today / 7 days / 30 days with tips, day-by-day list, payouts received (`/api/rd/earnings`).
- Test: `tests/test_next.py` (35). Not built yet: Amharic admin/shop/rider panels, bulk menu photos.

## Round 22: Trust and monitoring
- **Terms and Privacy pages** (`/terms`, `/privacy`, linked in the public footer, sitemap and login screen). Plain-language template, edit `bot/public.py` to change wording. Have it reviewed locally before launch.
- **Error alerts**: any Mini App API crash, cron task failure or bot error alerts admins in chat (same error once per 10 min, max 8 alerts/hour, sent in the background) and is recorded in the audit log (`error`). Admin Overview shows a red "N errors in 24h" card that opens the audit log filtered to errors.
- **Shop insights** (Shop tab > Sales report > Best sellers & busy hours): sales, net after commission, average order, cancelled, repeat customers, busy-hours chart, best sellers, day by day. Owner and admin only (not staff).
- Test: `tests/test_trust.py`.

## Round 23: brand and design system (renamed to Mesob Delivery in round 27)
- **Brand:** name "Mesob Delivery" (config `BRAND_NAME`; if your `.env` sets BRAND_NAME, change it there). Logo = orange rounded mark with a mesob (covered basket table) and speed lines, wordmark "Mesob **Delivery**". Served at `/logo.svg` (also the favicon).
- **Rules:** warm neutral base (`#f7f5f2`), ink `#1b1714` for text/banners, ONE orange `#e8590c` for the main action; green/amber/red only for status. Inter + Noto Sans Ethiopic. Three radii only (12/16/24), pills 99. Line icons only (no emoji in the interface; an observer in `index.html` swaps UI emoji for line icons, add new ones to `EMO`/`ICONS`). Chat messages keep emoji.
- Dark ink promo banners and wallet card, neutral sand placeholders for shops/items without photos, translucent top and bottom bars, softer shadows, tabular numbers.
- Public pages and login screen use the same logo and style.
- Round 23b: motion (tap feedback, sheet/toast animations, image fade-in, staggered screen entry), home "Top rated" row + "All shops" title, larger panel text and tiles.
- Round 23c: order tracking redesign (status hero with progress, compact pay card, PIN boxes, receipt). ETA removed from the live map card.
- Round 23d: busy overlay ('Uploading… please wait' + spinner) for payment screenshots, receipt check, problem reports and all photo/document uploads.
- Round 23e: live chat/map fixes (order page no longer reloads the map every 10 s, typed text kept, failed chat sends keep the text, double-send blocked, stale-location note). Tests: tests/test_live.py, tests/live_ui.mjs.
- Round 24: bug hunt. API stress test (tests/fuzz_api.py, 11k malformed requests, 0 server errors), request bodies sanitised, place-order no longer sticks on network failure, 'Order placed' confirmation restored, global error toast. UI purchase flow test: tests/purchase_ui.mjs.
- Round 25: bot hardening. tests/fuzz_bot.py (4,000 odd/stale chat events, 0 errors), stale buttons now say 'out of date' instead of raising alerts, empty-cart/stale-checkout and malformed-update guards. tests/perf_scale.py: 300 shops, 12k items, 60k orders, every screen under 40 ms.


## Round 26 - every-angle QA sweep
- Support role could reach payouts, statement and broadcast/send: now blocked (`_SUPPORT_DENY`); "go-bc" tile hidden.
- Stock oversell race fixed: atomic reserve inside the order transaction (`stock.OutOfStock`).
- Bigger tap targets, non-blocking Inter font, shop list prefetched in parallel with bootstrap (in-flight cache).
- New tests: authz_matrix, races, fuzz_api, fuzz_bot, perf_scale, audit_ui, load_ui.
