"""Read a Telebirr / CBE receipt page and check it against an order.

Safe by design: anything we cannot read or are unsure about returns code "unreadable"
so the payment goes to a human, never to an automatic approval.
"""
import calendar
import html as htmllib
import io
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from .. import db

log = logging.getLogger("bot.receipts")

TELE_ID = re.compile(r"^[A-Z0-9]{10}$")
CBE_FT = re.compile(r"^FT[0-9A-Z]{10}(\d{8})?$")
MAX_BYTES = 3 * 1024 * 1024


def detect(text):
    """-> (provider, ref, url_or_None) or None. Accepts a transaction ID or a receipt link."""
    text = (text or "").strip()
    if not text or len(text) > 300:
        return None
    if text.lower().startswith(("http://", "https://")):
        u = urllib.parse.urlparse(text)
        host = (u.hostname or "").lower()
        if host.endswith("ethiotelecom.et"):
            ref = u.path.rstrip("/").split("/")[-1].upper()
            return ("telebirr", ref, text) if TELE_ID.match(ref) and re.search(r"\d", ref) else None
        if host.endswith("cbe.com.et"):
            ref = (urllib.parse.parse_qs(u.query).get("id") or [u.path.rstrip("/").split("/")[-1]])[0].upper()
            return ("cbe", ref, text) if ref else None
        return None
    ref = re.sub(r"\s+", "", text).upper()
    if CBE_FT.match(ref):
        return "cbe", ref, None
    if TELE_ID.match(ref) and re.search(r"\d", ref):
        return "telebirr", ref, None
    return None


def build_url(provider, ref):
    if provider == "telebirr":
        return db.setting("receipt_url_telebirr").replace("{ref}", ref)
    acct = re.sub(r"\D", "", db.setting("auto_pay_cbe_account"))[-8:]
    if len(ref) == 12 and acct:  # bare FT reference needs the account suffix
        ref = ref + acct
    return db.setting("receipt_url_cbe").replace("{ref}", ref)


class FetchError(Exception):
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind  # "notfound" | "unreachable"


def _http_get(url):
    """Returns (content_type, bytes). Replaced in tests."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; DeliveryBot)"})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            return r.headers.get("Content-Type", ""), r.read(MAX_BYTES)
    except urllib.error.HTTPError as e:
        raise FetchError("notfound" if e.code in (400, 404) else "unreachable")
    except Exception:
        raise FetchError("unreachable")


def _pdf_text(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    try:
        return " ".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(data)).pages)
    except Exception:
        return ""


def page_text(ctype, data):
    if data[:4] == b"%PDF" or "pdf" in ctype.lower():
        return re.sub(r"\s+", " ", _pdf_text(data)).strip()
    raw = data.decode("utf-8", "replace")
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", htmllib.unescape(raw)).strip()


_NUM = r"([\d]{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)"


def _num(s):
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def parse(text):
    """Pull amount / receiver / status / time out of flattened receipt text."""
    out = {"amount": None, "receiver": "", "completed": None, "ts": None}
    for pat in (r"Settled Amount\s*[:\-]?\s*(?:ETB|Birr)?\s*" + _NUM,
                r"(?:Transferred|Transfer|Transaction)\s+Amount\s*[:\-]?\s*(?:ETB|Birr)?\s*" + _NUM,
                r"Total (?:Paid )?Amount\s*[:\-]?\s*(?:ETB|Birr)?\s*" + _NUM,
                r"Amount\s*[:\-]?\s*(?:ETB|Birr)?\s*" + _NUM):
        m = re.search(pat, text, re.I)
        if m and _num(m.group(1)):
            out["amount"] = _num(m.group(1))
            break
    m = re.search(r"(?:Credited Party|Receiver|Beneficiary)(.{0,160})", text, re.I)
    if m:
        out["receiver"] = m.group(1)
    low = text.lower()
    if re.search(r"\b(failed|reversed|declined|cancel+ed|pending)\b", low):
        out["completed"] = False
    elif re.search(r"\b(completed|success|successful)\b", low):
        out["completed"] = True
    for pat, fmts in ((r"(\d{1,2}[-/]\d{1,2}[-/]\d{4}[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AP]M)?)",
                       ("%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M",
                        "%d-%m-%Y %I:%M:%S %p", "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p")),
                      (r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)", ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"))):
        m = re.search(pat, text)
        if m:
            raw = m.group(1).replace("T", " ")
            for f in fmts:
                try:
                    out["ts"] = calendar.timegm(datetime.strptime(raw, f).timetuple()) - 3 * 3600  # Ethiopia = UTC+3
                    break
                except ValueError:
                    continue
            if out["ts"]:
                break
    return out


def _receiver_ok(receiver, tokens):
    hay = re.sub(r"[\s*\-]", "", receiver).lower()
    return any(re.sub(r"[\s*\-]", "", t).lower() in hay for t in tokens if t.strip())


def verify(text, expected, now_ts=None):
    """-> dict(code, provider, ref, amount, receiver, detail). code is 'ok' or a reason."""
    det = detect(text)
    if not det:
        return {"code": "bad_ref"}
    provider, ref, url = det
    res = {"provider": provider, "ref": ref, "amount": None}
    tokens = [x.strip() for x in db.setting("auto_pay_receivers").split(",") if x.strip()]
    if not tokens:
        return dict(res, code="unreadable", detail="Set 'auto_pay_receivers' first")
    if provider == "cbe" and not url and len(ref) == 12 and not re.sub(r"\D", "", db.setting("auto_pay_cbe_account")):
        return dict(res, code="unreadable", detail="Set 'auto_pay_cbe_account' for CBE references")
    try:
        ctype, data = _http_get(url or build_url(provider, ref))
    except FetchError as e:
        return dict(res, code="invalid" if e.kind == "notfound" else "unreadable", detail=e.kind)
    info = parse(page_text(ctype, data))
    res.update(amount=info["amount"], receiver=info["receiver"][:80])
    if info["amount"] is None or not info["receiver"] or info["completed"] is None or not info["ts"]:
        return dict(res, code="unreadable", detail="Could not read all fields")
    if info["completed"] is False:
        return dict(res, code="not_completed")
    if not _receiver_ok(info["receiver"], tokens):
        return dict(res, code="wrong_receiver")
    if info["amount"] + 0.5 < expected:
        return dict(res, code="wrong_amount")
    ts = now_ts or int(time.time())
    if ts - info["ts"] > db.setting("auto_pay_max_age_h") * 3600 or info["ts"] - ts > 3600:
        return dict(res, code="too_old")
    return dict(res, code="ok")
