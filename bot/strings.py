"""Customer-facing strings used by services (English + Amharic)."""
from . import i18n

i18n.add({
    "st_awaiting_payment": {"en": "💳 Waiting for your payment", "am": "💳 ክፍያ በመጠበቅ ላይ"},
    "st_payment_review": {"en": "🔎 Checking your payment", "am": "🔎 ክፍያዎ እየተረጋገጠ ነው"},
    "st_awaiting_shop": {"en": "⏳ Waiting for the shop to accept", "am": "⏳ ሱቁ እስኪቀበል በመጠበቅ ላይ"},
    "st_preparing": {"en": "👨‍🍳 Being prepared", "am": "👨‍🍳 እየተዘጋጀ ነው"},
    "st_awaiting_balance": {"en": "💳 Ready — balance payment needed", "am": "💳 ዝግጁ — ቀሪ ክፍያ ያስፈልጋል"},
    "st_ready": {"en": "✅ Ready for pickup", "am": "✅ ለመነሳት ዝግጁ"},
    "st_picked_up": {"en": "🛵 On the way to you", "am": "🛵 ወደ እርስዎ በመምጣት ላይ"},
    "st_delivered": {"en": "🎉 Delivered", "am": "🎉 ደርሷል"},
    "st_cancelled": {"en": "❌ Cancelled", "am": "❌ ተሰርዟል"},
    "l_subtotal": {"en": "Items", "am": "የእቃዎች ዋጋ"},
    "l_delivery": {"en": "Delivery", "am": "ማድረሻ"},
    "l_discount": {"en": "Discount", "am": "ቅናሽ"},
    "l_tip": {"en": "Rider tip", "am": "ለአሽከርካሪ ጉርሻ"},
    "l_wallet": {"en": "Wallet credit", "am": "ከቦርሳ"},
    "l_points": {"en": "Points used (birr)", "am": "ነጥብ (ብር)"},
    "l_total": {"en": "Total to pay", "am": "ጠቅላላ ክፍያ"},
    "l_deposit_split": {"en": "Deposit now: {dep} · Balance on ready: {bal}", "am": "አሁን ቅድመ ክፍያ፦ {dep} · ቀሪ ሲዘጋጅ፦ {bal}"},
    "l_scheduled": {"en": "Scheduled for", "am": "የተያዘበት ጊዜ"},
    "l_pin": {"en": "Delivery PIN (give to rider)", "am": "የርክክብ ኮድ (ለአሽከርካሪ ይስጡ)"},
    "n_payment_ok": {"en": "✅ Payment confirmed for order #{code}. Sent to the shop!", "am": "✅ የትዕዛዝ #{code} ክፍያ ተረጋግጧል። ለሱቁ ተልኳል!"},
    "n_payment_rejected": {"en": "❌ Payment for order #{code} was not accepted: {reason}\nPlease send a clear screenshot again.",
                           "am": "❌ የትዕዛዝ #{code} ክፍያ አልተቀበለም፦ {reason}\nእባክዎ ግልጽ ስክሪንሾት እንደገና ይላኩ።"},
    "n_accepted": {"en": "👨‍🍳 <b>{shop}</b> accepted order #{code}. Estimated delivery in about {minutes} min.",
                   "am": "👨‍🍳 <b>{shop}</b> ትዕዛዝ #{code} ተቀብሏል። በግምት በ{minutes} ደቂቃ ይደርሳል።"},
    "n_rejected": {"en": "😔 <b>{shop}</b> could not take order #{code}: {reason}\n{extra}",
                   "am": "😔 <b>{shop}</b> ትዕዛዝ #{code} መቀበል አልቻለም፦ {reason}\n{extra}"},
    "n_cancelled": {"en": "❌ Order #{code} was cancelled: {reason}\n{extra}", "am": "❌ ትዕዛዝ #{code} ተሰርዟል፦ {reason}\n{extra}"},
    "n_refund_wallet": {"en": "💰 {amount} was returned to your wallet.", "am": "💰 {amount} ወደ ቦርሳዎ ተመልሷል።"},
    "n_ready_balance": {"en": "✅ Order #{code} is ready! Please pay the remaining {amount} so we can send a rider.",
                        "am": "✅ ትዕዛዝ #{code} ዝግጁ ነው! አሽከርካሪ እንዲላክ ቀሪውን {amount} ይክፈሉ።"},
    "n_picked": {"en": "🛵 {rider} picked up order #{code}. Your delivery PIN: <b>{pin}</b> (tell it to the rider on arrival).",
                 "am": "🛵 {rider} ትዕዛዝ #{code} ተረክቧል። የርክክብ ኮድዎ፦ <b>{pin}</b> (ሲደርስ ለአሽከርካሪው ይንገሩ)።"},
    "n_delivered": {"en": "🎉 Order #{code} delivered. Enjoy! You earned {pts} points.", "am": "🎉 ትዕዛዝ #{code} ደርሷል። መልካም ጊዜ! {pts} ነጥብ አግኝተዋል።"},
    "n_rider_assigned": {"en": "🛵 {rider} ({phone}) will deliver your order #{code}.", "am": "🛵 {rider} ({phone}) ትዕዛዝ #{code} ያደርሳል።"},
    "btn_track": {"en": "📍 Track order", "am": "📍 ትዕዛዙን ተከታተል"},
    "btn_msg_rider": {"en": "💬 Message rider", "am": "💬 አሽከርካሪውን አውራ"},
    "btn_pay_balance": {"en": "💳 Pay balance", "am": "💳 ቀሪ ክፍያ ክፈል"},
    "btn_rate": {"en": "⭐ Rate", "am": "⭐ ደረጃ ስጥ"},
    "btn_remind": {"en": "🔔 Remind me yearly", "am": "🔔 በየዓመቱ አስታውሰኝ"},
    "btn_reorder": {"en": "🔁 Order again", "am": "🔁 እንደገና እዘዝ"},
    "btn_send_screenshot": {"en": "📸 Send payment screenshot", "am": "📸 የክፍያ ስክሪንሾት ላክ"},
    "ref_friend_reward": {"en": "🎁 Welcome gift! {amount} birr added to your wallet.", "am": "🎁 የእንኳን ደህና መጡ ስጦታ! {amount} ብር ወደ ቦርሳዎ ተጨምሯል።"},
    "ref_inviter_reward": {"en": "🎁 Your friend ordered! {amount} birr added to your wallet.", "am": "🎁 ጓደኛዎ አዘዘ! {amount} ብር ወደ ቦርሳዎ ተጨምሯል።"},
})

i18n.add({
    "late_sorry": {"en": "⏰ Sorry, order #{code} is taking longer than promised. We're on it!",
                   "am": "⏰ ይቅርታ፣ ትዕዛዝ #{code} ከተባለው በላይ እየዘገየ ነው። እየተከታተልን ነው!"},
    "reminder_msg": {"en": "🎂 A year ago you ordered from <b>{shop}</b> for a special day. Order again?",
                     "am": "🎂 ከአንድ ዓመት በፊት ለልዩ ቀን ከ<b>{shop}</b> አዘዋል። እንደገና ይዘዙ?"},
})

i18n.add({
    "step_paid": {"en": "Paid", "am": "ተከፍሏል"},
    "step_accepted": {"en": "Shop accepted", "am": "ሱቁ ተቀብሏል"},
    "step_preparing": {"en": "Preparing", "am": "እየተዘጋጀ"},
    "step_onway": {"en": "On the way", "am": "በመንገድ ላይ"},
    "step_delivered": {"en": "Delivered", "am": "ደርሷል"},
    "btn_quick_add": {"en": "➕", "am": "➕"},
    "popular": {"en": "🔥 Popular here", "am": "🔥 እዚህ ተወዳጅ"},
})

i18n.add({"btn_open_app": {"en": "🛍 Open the app (photos & easy ordering)", "am": "🛍 መተግበሪያውን ክፈት (ፎቶዎች እና ቀላል ትዕዛዝ)"}})
