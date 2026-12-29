"""قلب برنامج ورشة المركز: قاعدة البيانات والمنطق والنسخ والتحديث.

لا يعتمد هذا الملف على PySide6، حتى يمكن اختبار الدورتين كاملتين
(استلام ← تمت الصيانة ← تسليم، واستلام ← لم تتم ← تسليم) آلياً.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from . import COMPANY_NAME, __version__

# ---------------------------------------------------------------- الحالات
IN_REPAIR = "in_repair"
SUSPENDED = "suspended"
READY = "ready"
FAILED = "failed"          # لم تتم الصيانة، بانتظار إرجاعها للزبون
DELIVERED = "delivered"

STATUS_AR = {
    IN_REPAIR: "قيد الصيانة",
    SUSPENDED: "معلّق",
    READY: "جاهز للتسليم",
    FAILED: "لم تتم الصيانة",
    DELIVERED: "تم التسليم",
}
STATUS_COLOR = {
    IN_REPAIR: "#2563eb",
    SUSPENDED: "#ea7814",
    READY: "#16a34a",
    FAILED: "#dc2626",
    DELIVERED: "#64748b",
}
FAIL_REASONS = ["لا توجد قطعة غيار", "غير قابلة للإصلاح", "رفض الزبون", "أخرى"]
DEFAULT_DEPARTMENTS = ["الكهربائيات", "التكييف", "التبريد", "الغسالات",
                       "الأجهزة الصغيرة", "الشاشات والصوتيات", "أخرى"]
DEFAULT_TERMS = ("إحضار هذه الفاتورة أو رقمها عند الاستلام.\n"
                 "القطع غير المستلمة بعد 30 يوماً من إبلاغ الزبون لا يتحمل المركز مسؤوليتها.\n"
                 "الضمان على الإصلاح المذكور فقط، ولا يشمل أعطالاً أخرى.")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def data_dir() -> Path:
    """البيانات خارج مجلد البرنامج دائماً، فلا يمسحها التحديث."""
    override = os.environ.get("WARSHAT_DATA_DIR")
    if override:
        p = Path(override)
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", Path.home())) / "WarshatAlMarkaz"
    else:
        p = Path.home() / ".local" / "share" / "WarshatAlMarkaz"
    p.mkdir(parents=True, exist_ok=True)
    (p / "photos").mkdir(exist_ok=True)
    (p / "backups").mkdir(exist_ok=True)
    return p


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("00966"):
        digits = digits[5:]
    elif digits.startswith("966") and len(digits) > 9:
        digits = digits[3:]
    if digits and not digits.startswith("0"):
        digits = "0" + digits
    return digits


def money(v) -> str:
    v = float(v or 0)
    return f"{v:,.2f}".rstrip("0").rstrip(".") + " ر.س"


# ---------------------------------------------------------------- قاعدة البيانات
SCHEMA = """
CREATE TABLE IF NOT EXISTS customers(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  phone TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS counters(
  year INTEGER PRIMARY KEY,
  last_no INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_no TEXT NOT NULL UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  department TEXT NOT NULL,
  manager TEXT DEFAULT '',
  item TEXT NOT NULL,
  brand_model TEXT DEFAULT '',
  serial TEXT DEFAULT '',
  fault TEXT NOT NULL,
  accessories TEXT DEFAULT '',
  photo_path TEXT DEFAULT '',
  expected_at TEXT DEFAULT '',
  estimated_cost REAL DEFAULT 0,
  deposit REAL DEFAULT 0,
  final_cost REAL,
  internal_notes TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'in_repair',
  repair_done TEXT DEFAULT '',
  fail_reason TEXT DEFAULT '',
  suspend_reason TEXT DEFAULT '',
  followup_at TEXT DEFAULT '',
  received_at TEXT NOT NULL,
  ready_at TEXT DEFAULT '',
  delivered_at TEXT DEFAULT '',
  receiver_name TEXT DEFAULT '',
  collected REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  kind TEXT NOT NULL,
  detail TEXT DEFAULT '',
  at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  kind TEXT NOT NULL,           -- deposit / final / refund
  amount REAL NOT NULL,
  at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status, received_at);
CREATE INDEX IF NOT EXISTS idx_tickets_customer ON tickets(customer_id);
CREATE INDEX IF NOT EXISTS idx_events_ticket ON events(ticket_id, at);
"""

DEFAULT_SETTINGS = {
    "company_name": COMPANY_NAME,
    "company_phone": "",
    "logo_path": "",
    "terms": DEFAULT_TERMS,
    "departments": json.dumps(DEFAULT_DEPARTMENTS, ensure_ascii=False),
    "managers": "{}",
    "printer_kind": "a4",          # a4 / thermal80
    "theme": "light",              # light / dark
    "backup_dir2": "",
    "github_repo": "zozoaooc/warshat-almarkaz",
    "manager_password_hash": "",
    "last_daily_backup": "",
}


class Store:
    def __init__(self, db_path: Path | None = None):
        self.dir = data_dir()
        self.db_path = Path(db_path) if db_path else self.dir / "warshat.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            self.conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ------------------------------------------------------------ الإعدادات
    def get_setting(self, key, default=""):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
        self.conn.commit()

    def departments(self):
        try:
            return json.loads(self.get_setting("departments")) or DEFAULT_DEPARTMENTS
        except Exception:
            return DEFAULT_DEPARTMENTS

    def managers(self):
        try:
            return json.loads(self.get_setting("managers") or "{}")
        except Exception:
            return {}

    # ------------------------------------------------------------ كلمة مرور المدير
    def set_manager_password(self, password: str):
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
        self.set_setting("manager_password_hash", f"{salt}${digest.hex()}")

    def check_manager_password(self, password: str) -> bool:
        stored = self.get_setting("manager_password_hash")
        if not stored or "$" not in stored:
            return False
        salt, hexdigest = stored.split("$", 1)
        digest = hashlib.pbkdf2_hmac("sha256", (password or "").encode(),
                                      bytes.fromhex(salt), 120_000)
        return hmac.compare_digest(digest.hex(), hexdigest)

    def has_manager_password(self) -> bool:
        return bool(self.get_setting("manager_password_hash"))

    # ------------------------------------------------------------ الزبائن
    def customer_by_phone(self, phone: str):
        phone = normalize_phone(phone)
        if not phone:
            return None
        return self.conn.execute("SELECT * FROM customers WHERE phone=?", (phone,)).fetchone()

    def customer_history(self, phone: str):
        cust = self.customer_by_phone(phone)
        if not cust:
            return []
        return self.conn.execute(
            "SELECT * FROM tickets WHERE customer_id=? ORDER BY received_at DESC",
            (cust["id"],)).fetchall()

    # ------------------------------------------------------------ الاستلام
    def create_ticket(self, *, name, phone, department, item, fault,
                      manager="", brand_model="", serial="", accessories="",
                      photo_path="", expected_at="", estimated_cost=0,
                      deposit=0, internal_notes="") -> dict:
        name, phone = (name or "").strip(), normalize_phone(phone)
        department, item, fault = (department or "").strip(), (item or "").strip(), (fault or "").strip()
        missing = [label for label, val in
                   [("اسم الزبون", name), ("الهاتف", phone), ("القسم", department),
                    ("القطعة", item), ("العطل", fault)] if not val]
        if missing:
            raise ValueError("خانات إلزامية ناقصة: " + "، ".join(missing))
        if len(phone) < 9:
            raise ValueError("رقم الهاتف غير صحيح")
        deposit = float(deposit or 0)
        estimated_cost = float(estimated_cost or 0)
        if deposit < 0 or estimated_cost < 0:
            raise ValueError("المبالغ لا تكون سالبة")

        saved_photo = ""
        if photo_path and Path(photo_path).exists():
            dest = self.dir / "photos" / f"{datetime.now():%Y%m%d%H%M%S}_{Path(photo_path).name}"
            shutil.copy2(photo_path, dest)
            saved_photo = str(dest)

        cur = self.conn.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            cust = cur.execute("SELECT id FROM customers WHERE phone=?", (phone,)).fetchone()
            if cust:
                customer_id = cust["id"]
                cur.execute("UPDATE customers SET name=? WHERE id=?", (name, customer_id))
            else:
                cur.execute("INSERT INTO customers(name,phone,created_at) VALUES(?,?,?)",
                            (name, phone, now_iso()))
                customer_id = cur.lastrowid
            year = datetime.now().year
            cur.execute("INSERT INTO counters(year,last_no) VALUES(?,0) "
                        "ON CONFLICT(year) DO NOTHING", (year,))
            cur.execute("UPDATE counters SET last_no=last_no+1 WHERE year=?", (year,))
            no = cur.execute("SELECT last_no FROM counters WHERE year=?", (year,)).fetchone()[0]
            invoice_no = f"EC-{year}-{no:05d}"
            cur.execute(
                """INSERT INTO tickets(invoice_no,customer_id,department,manager,item,
                   brand_model,serial,fault,accessories,photo_path,expected_at,
                   estimated_cost,deposit,internal_notes,status,received_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (invoice_no, customer_id, department, manager.strip(), item,
                 brand_model.strip(), serial.strip(), fault, accessories.strip(),
                 saved_photo, expected_at or "", estimated_cost, deposit,
                 internal_notes.strip(), IN_REPAIR, now_iso()))
            ticket_id = cur.lastrowid
            cur.execute("INSERT INTO events(ticket_id,kind,detail,at) VALUES(?,?,?,?)",
                        (ticket_id, "received", "تم الاستلام", now_iso()))
            if deposit > 0:
                cur.execute("INSERT INTO payments(ticket_id,kind,amount,at) VALUES(?,?,?,?)",
                            (ticket_id, "deposit", deposit, now_iso()))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return self.get_ticket(ticket_id)

    # ------------------------------------------------------------ القراءة والبحث
    _SELECT = ("SELECT t.*, c.name AS customer_name, c.phone AS customer_phone "
               "FROM tickets t JOIN customers c ON c.id=t.customer_id ")

    def get_ticket(self, ticket_id) -> dict | None:
        row = self.conn.execute(self._SELECT + "WHERE t.id=?", (ticket_id,)).fetchone()
        return dict(row) if row else None

    def get_by_invoice(self, invoice_no: str) -> dict | None:
        row = self.conn.execute(self._SELECT + "WHERE UPPER(t.invoice_no)=UPPER(?)",
                                ((invoice_no or "").strip(),)).fetchone()
        return dict(row) if row else None

    def search(self, text: str, status: str | None = None):
        text = (text or "").strip()
        sql = self._SELECT + "WHERE 1=1"
        args = []
        if status:
            sql += " AND t.status=?"
            args.append(status)
        if text:
            like = f"%{text}%"
            digits = normalize_phone(text)
            sql += (" AND (t.invoice_no LIKE ? OR c.name LIKE ? OR c.phone LIKE ? "
                    "OR t.item LIKE ? OR t.serial LIKE ?)")
            args += [like, like, f"%{digits}%" if digits else like, like, like]
        sql += " ORDER BY t.received_at ASC"   # الأقدم أولاً
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def counts(self) -> dict:
        out = {s: 0 for s in STATUS_AR}
        for row in self.conn.execute("SELECT status, COUNT(*) n FROM tickets GROUP BY status"):
            out[row["status"]] = row["n"]
        return out

    def overdue(self):
        today = datetime.now().isoformat(timespec="seconds")
        rows = self.conn.execute(
            self._SELECT + "WHERE t.status IN (?,?,?) AND t.expected_at<>'' "
                           "AND t.expected_at<? ORDER BY t.expected_at ASC",
            (IN_REPAIR, SUSPENDED, READY, today)).fetchall()
        return [dict(r) for r in rows]

    def events(self, ticket_id):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM events WHERE ticket_id=? ORDER BY at, id", (ticket_id,)).fetchall()]

    def daily_summary(self, day: str | None = None) -> dict:
        day = day or datetime.now().strftime("%Y-%m-%d")
        def count(sql, *a):
            return self.conn.execute(sql, a).fetchone()[0]
        received = count("SELECT COUNT(*) FROM tickets WHERE substr(received_at,1,10)=?", day)
        done = count("SELECT COUNT(*) FROM events WHERE kind IN ('ready','failed') "
                     "AND substr(at,1,10)=?", day)
        delivered = count("SELECT COUNT(*) FROM tickets WHERE substr(delivered_at,1,10)=?", day)
        collected = count("SELECT COALESCE(SUM(amount),0) FROM payments "
                          "WHERE substr(at,1,10)=? AND kind IN ('deposit','final')", day)
        refunded = count("SELECT COALESCE(SUM(amount),0) FROM payments "
                         "WHERE substr(at,1,10)=? AND kind='refund'", day)
        return {"received": received, "done": done, "delivered": delivered,
                "overdue": len(self.overdue()),
                "collected": float(collected) - float(refunded)}

    # ------------------------------------------------------------ تغيير الحالة
    def _event(self, ticket_id, kind, detail):
        self.conn.execute("INSERT INTO events(ticket_id,kind,detail,at) VALUES(?,?,?,?)",
                          (ticket_id, kind, detail, now_iso()))

    def _require(self, ticket_id, allowed):
        t = self.get_ticket(ticket_id)
        if not t:
            raise ValueError("الفاتورة غير موجودة")
        if t["status"] not in allowed:
            raise ValueError(f"لا يمكن تنفيذ هذا الإجراء والحالة الحالية: {STATUS_AR[t['status']]}")
        return t

    def complete_repair(self, ticket_id, repair_done: str, final_cost: float):
        self._require(ticket_id, (IN_REPAIR, SUSPENDED))
        if not (repair_done or "").strip():
            raise ValueError("اكتب ما تم إصلاحه")
        final_cost = float(final_cost or 0)
        if final_cost < 0:
            raise ValueError("الكلفة لا تكون سالبة")
        self.conn.execute(
            "UPDATE tickets SET status=?, repair_done=?, final_cost=?, ready_at=?, "
            "suspend_reason='', followup_at='' WHERE id=?",
            (READY, repair_done.strip(), final_cost, now_iso(), ticket_id))
        self._event(ticket_id, "ready", f"تمت الصيانة: {repair_done.strip()} — الكلفة {money(final_cost)}")
        self.conn.commit()
        return self.get_ticket(ticket_id)

    def fail_repair(self, ticket_id, reason: str, note: str = ""):
        self._require(ticket_id, (IN_REPAIR, SUSPENDED))
        if reason not in FAIL_REASONS:
            raise ValueError("اختر سبب عدم إتمام الصيانة")
        full = reason + (f" — {note.strip()}" if note.strip() else "")
        self.conn.execute(
            "UPDATE tickets SET status=?, fail_reason=?, final_cost=0, ready_at=?, "
            "suspend_reason='', followup_at='' WHERE id=?",
            (FAILED, full, now_iso(), ticket_id))
        self._event(ticket_id, "failed", f"لم تتم الصيانة: {full}")
        self.conn.commit()
        return self.get_ticket(ticket_id)

    def suspend(self, ticket_id, reason: str, followup_at: str = ""):
        self._require(ticket_id, (IN_REPAIR,))
        if not (reason or "").strip():
            raise ValueError("اكتب سبب التعليق")
        self.conn.execute(
            "UPDATE tickets SET status=?, suspend_reason=?, followup_at=? WHERE id=?",
            (SUSPENDED, reason.strip(), followup_at or "", ticket_id))
        self._event(ticket_id, "suspended",
                    f"تعليق: {reason.strip()}" + (f" — متابعة {followup_at}" if followup_at else ""))
        self.conn.commit()
        return self.get_ticket(ticket_id)

    def resume(self, ticket_id):
        self._require(ticket_id, (SUSPENDED,))
        self.conn.execute(
            "UPDATE tickets SET status=?, suspend_reason='', followup_at='' WHERE id=?",
            (IN_REPAIR, ticket_id))
        self._event(ticket_id, "resumed", "استئناف الصيانة")
        self.conn.commit()
        return self.get_ticket(ticket_id)

    def remaining(self, t: dict) -> float:
        """الموجب: يدفعه الزبون. السالب: يُعاد له من العربون."""
        final = t["final_cost"] if t["final_cost"] is not None else t["estimated_cost"]
        return float(final or 0) - float(t["deposit"] or 0)

    def deliver(self, ticket_id, receiver_name: str,
                money_confirmed: bool, accessories_confirmed: bool):
        t = self._require(ticket_id, (READY, FAILED))
        if t["delivered_at"]:
            raise ValueError("هذه القطعة سُلّمت من قبل، ولا يمكن تسليمها مرتين")
        if not (receiver_name or "").strip():
            raise ValueError("اكتب اسم المستلم")
        if not money_confirmed:
            raise ValueError("أكّد استلام المبلغ أولاً")
        if t["accessories"] and not accessories_confirmed:
            raise ValueError("أكّد إرجاع الملحقات أولاً")
        due = self.remaining(t)
        collected = max(due, 0.0)
        refund = max(-due, 0.0)
        cur = self.conn.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            cur.execute(
                "UPDATE tickets SET status=?, delivered_at=?, receiver_name=?, collected=? "
                "WHERE id=? AND delivered_at=''",
                (DELIVERED, now_iso(), receiver_name.strip(), collected, ticket_id))
            if cur.rowcount != 1:
                raise ValueError("هذه القطعة سُلّمت من قبل، ولا يمكن تسليمها مرتين")
            if collected > 0:
                cur.execute("INSERT INTO payments(ticket_id,kind,amount,at) VALUES(?,?,?,?)",
                            (ticket_id, "final", collected, now_iso()))
            if refund > 0:
                cur.execute("INSERT INTO payments(ticket_id,kind,amount,at) VALUES(?,?,?,?)",
                            (ticket_id, "refund", refund, now_iso()))
            label = "لم تتم الصيانة" if t["status"] == FAILED else "تمت الصيانة"
            cur.execute("INSERT INTO events(ticket_id,kind,detail,at) VALUES(?,?,?,?)",
                        (ticket_id, "delivered",
                         f"سُلّمت إلى {receiver_name.strip()} ({label}) — "
                         f"المقبوض {money(collected)}"
                         + (f"، أُعيد للزبون {money(refund)}" if refund else ""), now_iso()))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return self.get_ticket(ticket_id)

    def undo_delivery(self, ticket_id, manager_password: str, reason: str):
        t = self._require(ticket_id, (DELIVERED,))
        if not self.has_manager_password():
            raise ValueError("عيّن كلمة مرور المدير من الإعدادات أولاً")
        if not self.check_manager_password(manager_password):
            raise ValueError("كلمة مرور المدير غير صحيحة")
        if not (reason or "").strip():
            raise ValueError("اكتب سبب التراجع عن التسليم")
        back_to = FAILED if t["fail_reason"] else READY
        cur = self.conn.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            cur.execute("DELETE FROM payments WHERE ticket_id=? AND kind IN ('final','refund')",
                        (ticket_id,))
            cur.execute("UPDATE tickets SET status=?, delivered_at='', receiver_name='', "
                        "collected=0 WHERE id=?", (back_to, ticket_id))
            cur.execute("INSERT INTO events(ticket_id,kind,detail,at) VALUES(?,?,?,?)",
                        (ticket_id, "delivery_undone",
                         f"تراجع المدير عن التسليم: {reason.strip()}", now_iso()))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return self.get_ticket(ticket_id)


# ---------------------------------------------------------------- باركود Code128
# أنماط العرض القياسية لقيم Code128 من 0 إلى 106
_C128 = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 "
    "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 "
    "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 "
    "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 "
    "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 "
    "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
    "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 "
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 "
    "114131 311141 411131 211412 211214 211232 2331112"
).split()


def code128_modules(text: str) -> str:
    """يعيد سلسلة 1/0 لباركود Code128-B مع رقم التحقق، قابلة للمسح."""
    values = [104]  # Start B
    for ch in text:
        o = ord(ch)
        if not (32 <= o <= 127):
            raise ValueError(f"حرف لا يدعمه الباركود: {ch}")
        values.append(o - 32)
    checksum = (values[0] + sum(i * v for i, v in enumerate(values[1:], 1))) % 103
    values += [checksum, 106]  # stop
    bits = []
    for v in values:
        pattern = _C128[v]
        bar = True
        for w in pattern:
            bits.append(("1" if bar else "0") * int(w))
            bar = not bar
    return "".join(bits)


def barcode_png_bytes(text: str, module_px: int = 3, height: int = 90) -> bytes:
    """PNG للباركود بالمكتبة القياسية فقط، بلا أي اعتماد خارجي."""
    import struct
    import zlib

    bits = "0" * 10 + code128_modules(text) + "0" * 10  # هامش أمان
    width = len(bits) * module_px
    rows = []
    for _ in range(height):
        row = bytearray([0])  # مرشح PNG: بلا
        px = bytearray()
        for b in bits:
            px += (b"\x00" if b == "1" else b"\xff") * module_px
        rows.append(bytes(row + px))
    raw = b"".join(rows)

    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)  # رمادي 8 بت
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- الفاتورة والوصل
def _esc(v) -> str:
    return html.escape(str(v if v is not None else ""))


def _fmt_dt(iso: str) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %I:%M %p").replace("AM", "ص").replace("PM", "م")
    except ValueError:
        return iso


def invoice_html(store: Store, t: dict, copy: str, thermal: bool = False,
                 delivery_receipt: bool = False) -> str:
    """copy: customer / manager. عربي RTL متصل، يصلح A4 وحرارية 80mm."""
    import base64
    company = store.get_setting("company_name", COMPANY_NAME)
    phone = store.get_setting("company_phone")
    terms = store.get_setting("terms", DEFAULT_TERMS)
    logo = store.get_setting("logo_path")
    logo_html = ""
    if logo and Path(logo).exists():
        mime = "image/png" if logo.lower().endswith(".png") else "image/jpeg"
        logo_html = (f'<img src="data:{mime};base64,'
                     f'{base64.b64encode(Path(logo).read_bytes()).decode()}" '
                     f'height="52"/>')  # مقاس ثابت: QTextDocument يتجاهل max-height فيطبع الشعار بحجمه الطبيعي الضخم
    barcode = base64.b64encode(barcode_png_bytes(t["invoice_no"])).decode()
    remaining = store.remaining(t)
    failed = t["status"] == FAILED or (t["status"] == DELIVERED and t["fail_reason"])
    title = "وصل تسليم" if delivery_receipt else "فاتورة صيانة"
    copy_label = "نسخة الزبون" if copy == "customer" else "نسخة مسؤول القسم"
    accent = "#16a34a" if copy == "customer" else "#ea7814"
    fs = 9 if thermal else 11
    width = "72mm" if thermal else "100%"

    def row(label, value, bold=False):
        b = "font-weight:bold;" if bold else ""
        return (f'<tr><td style="color:#64748b;padding:2px 0;width:38%">{_esc(label)}</td>'
                f'<td style="padding:2px 0;{b}">{_esc(value) if value else "—"}</td></tr>')

    rows = [
        row("رقم الفاتورة", t["invoice_no"], True),
        row("تاريخ الاستلام", _fmt_dt(t["received_at"])),
        row("الزبون", t["customer_name"], True),
        row("الهاتف", t["customer_phone"]),
        row("القطعة", t["item"] + (f" — {t['brand_model']}" if t["brand_model"] else ""), True),
        row("الرقم التسلسلي", t["serial"]),
        row("العطل", t["fault"]),
        row("الملحقات", t["accessories"]),
        row("موعد التسليم المتوقع", _fmt_dt(t["expected_at"])),
    ]
    if copy == "manager":
        rows += [
            row("القسم والمسؤول", t["department"] + (f"، {t['manager']}" if t["manager"] else "")),
            row("ملاحظات داخلية", t["internal_notes"]),
            row("ما تم إصلاحه", t["repair_done"]),
            row("سبب عدم الإتمام", t["fail_reason"]),
        ]
    if delivery_receipt:
        rows += [
            row("نتيجة الصيانة", "لم تتم الصيانة" if failed else "تمت الصيانة", True),
            row("المستلم", t["receiver_name"], True),
            row("تاريخ التسليم", _fmt_dt(t["delivered_at"])),
        ]

    final = t["final_cost"] if t["final_cost"] is not None else t["estimated_cost"]
    money_box = ""
    if copy == "customer":
        due_label = "المتبقي عند التسليم" if remaining >= 0 else "يُعاد للزبون من العربون"
        money_box = f"""
        <table width="100%" style="margin-top:8px" cellpadding="5">
          <tr><td>{'الكلفة النهائية' if t['final_cost'] is not None else 'الكلفة التقديرية'}</td>
              <td align="left"><b>{money(final)}</b></td></tr>
          <tr><td>العربون المدفوع</td><td align="left">{money(t['deposit'])}</td></tr>
          <tr><td><b>{due_label}</b></td>
              <td align="left" style="color:#16a34a"><b>{money(abs(remaining))}</b></td></tr>
        </table>"""
    manager_box = ""
    if copy == "manager":
        manager_box = ('<div style="background:#fff7ed;border:1px solid #fdba74;border-radius:8px;'
                       'padding:8px;margin-top:10px">للفني ومسؤول القسم فقط: امسح الباركود '
                       'لفتح بطاقة القطعة وتحديث حالتها، وسجّل ما تم إصلاحه والكلفة '
                       'النهائية قبل التسليم.</div>')
    failed_banner = ""
    if failed:
        failed_banner = ('<div style="background:#dc2626;color:white;text-align:center;'
                         'font-size:18px;font-weight:bold;padding:8px;border-radius:8px;'
                         'margin:10px 0">لم تتم الصيانة</div>')
    terms_html = ""
    if copy == "customer" and not delivery_receipt:
        terms_html = ('<div style="margin-top:12px;color:#475569;font-size:11px">'
                      '<b style="color:#12355b">الشروط</b><br>'
                      + "<br>".join(_esc(line) for line in terms.splitlines()) + "</div>")

    if thermal:
        header_html = f"""
  <table width="100%" cellpadding="8"><tr>
    <td style="background-color:#12355b" align="center">
      {logo_html}
      <div style="font-size:{fs+6}px;font-weight:bold;color:white">{_esc(company)}</div>
      <div style="color:#bfdbfe">ورشة المركز لصيانة القطع</div>
      <div dir="ltr" style="color:white">{_esc(phone)}</div>
      <div style="background-color:{accent};color:white"><b>{copy_label}</b></div>
    </td>
  </tr></table>"""
    else:
        header_html = f"""
  <table width="100%" cellpadding="10"><tr>
    <td style="background-color:#12355b">{logo_html}<div style="font-size:{fs+7}px;font-weight:bold;color:white">{_esc(company)}</div>
        <div style="color:#bfdbfe">ورشة المركز لصيانة القطع</div></td>
    <td align="left" width="34%" style="background-color:#12355b"><div dir="ltr" style="color:white">{_esc(phone)}</div>
        <table align="left" cellpadding="4"><tr>
          <td style="background-color:{accent};color:white"><b>{copy_label}</b></td>
        </tr></table></td>
  </tr></table>"""
    sign_label = ("توقيع المستلم:" if delivery_receipt or copy == "customer"
                  else "توقيع مسؤول القسم عند الاستلام:")
    return f"""<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">
<style>body{{font-family:'Segoe UI',Tahoma,Arial,sans-serif;font-size:{fs}px;color:#1f2937}}
table{{border-collapse:collapse}}</style></head><body>
<div style="width:{width};margin:auto">
  {header_html}
  <div style="text-align:center;font-size:{fs+5}px;font-weight:bold;margin:6px 0">{title}</div>
  <div style="text-align:center">
    <img src="data:image/png;base64,{barcode}" width="{'170' if thermal else '320'}" height="52"/>
    <div dir="ltr" style="font-weight:bold;letter-spacing:2px">{_esc(t['invoice_no'])}</div>
  </div>
  {failed_banner}
  <table width="100%">{''.join(rows)}</table>
  {money_box}{manager_box}{terms_html}
  <table width="100%" style="margin-top:18px"><tr>
    <td width="38%">{sign_label}</td>
    <td style="border-bottom:1px solid #64748b">&nbsp;</td>
  </tr></table>
</div></body></html>"""


# ---------------------------------------------------------------- واتساب
def whatsapp_message(store: Store, t: dict) -> str:
    company = store.get_setting("company_name", COMPANY_NAME)
    head = f"السلام عليكم {t['customer_name']}، معك {company} — ورشة المركز."
    item = f"قطعتك ({t['item']}) فاتورة {t['invoice_no']}"
    if t["status"] == READY:
        due = store.remaining(t)
        body = f"{item} جاهزة للتسليم. المتبقي: {money(max(due, 0))}."
    elif t["status"] == FAILED:
        body = f"{item}: نعتذر، لم تتم الصيانة ({t['fail_reason']}). تفضل باستلامها من الورشة."
    elif t["status"] == SUSPENDED:
        body = f"{item} معلّقة حالياً: {t['suspend_reason']}، وسنبلغك عند الاستئناف."
    elif t["status"] == DELIVERED:
        body = f"{item} تم تسليمها. شكراً لتعاملك معنا."
    else:
        body = f"{item} قيد الصيانة، والموعد المتوقع {_fmt_dt(t['expected_at'])}."
    return head + "\n" + body


def whatsapp_url(store: Store, t: dict) -> str:
    from urllib.parse import quote
    digits = re.sub(r"\D", "", t["customer_phone"])
    if digits.startswith("0"):
        digits = "966" + digits[1:]
    return f"https://wa.me/{digits}?text={quote(whatsapp_message(store, t))}"


# ---------------------------------------------------------------- النسخ الاحتياطي
def make_backup(store: Store, reason: str = "manual") -> Path:
    """نسخة SQLite سليمة حتى والبرنامج شغال، مع الاحتفاظ بآخر 30."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = store.dir / "backups" / f"warshat-{stamp}-{reason}.db"
    dest.parent.mkdir(parents=True, exist_ok=True)
    target = sqlite3.connect(dest)
    try:
        store.conn.backup(target)
    finally:
        target.close()
    # مجلد ثانٍ اختياري: فلاش أو سحابي
    dir2 = store.get_setting("backup_dir2")
    if dir2:
        try:
            Path(dir2).mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, Path(dir2) / dest.name)
        except OSError:
            pass  # الفلاش غير موصول لا يوقف العمل
    _prune_backups(store.dir / "backups", keep=30)
    if dir2 and Path(dir2).exists():
        _prune_backups(Path(dir2), keep=30)
    return dest


def _prune_backups(folder: Path, keep: int = 30):
    files = sorted(folder.glob("warshat-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        try:
            old.unlink()
        except OSError:
            pass


def list_backups(store: Store):
    folder = store.dir / "backups"
    return sorted(folder.glob("warshat-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)


def restore_backup(store: Store, backup_path) -> Path:
    """يحفظ نسخة من البيانات الحالية أولاً، ثم يسترجع."""
    backup_path = Path(backup_path)
    if not backup_path.exists():
        raise ValueError("ملف النسخة الاحتياطية غير موجود")
    # التحقق أن الملف قاعدة سليمة قبل لمس الحالية
    probe = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
    try:
        ok = probe.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {r[0] for r in probe.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        probe.close()
    if ok != "ok" or "tickets" not in tables:
        raise ValueError("ملف النسخة الاحتياطية تالف أو ليس من هذا البرنامج")
    safety = make_backup(store, reason="before-restore")
    store.conn.close()
    shutil.copy2(backup_path, store.db_path)
    for suffix in ("-wal", "-shm"):
        side = Path(str(store.db_path) + suffix)
        if side.exists():
            side.unlink()
    store.__init__(store.db_path)
    return safety


def daily_backup_if_needed(store: Store):
    today = datetime.now().strftime("%Y-%m-%d")
    if store.get_setting("last_daily_backup") != today:
        make_backup(store, reason="daily")
        store.set_setting("last_daily_backup", today)
        return True
    return False


# ---------------------------------------------------------------- التحديث عبر GitHub
def parse_version(v: str):
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in (nums + ["0", "0", "0"])[:3])


def check_update(repo: str, current: str = __version__, opener=None):
    """يفحص GitHub Releases بلا أي Token. يعيد dict أو None إن لا تحديث."""
    repo = (repo or "").strip().strip("/")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("صيغة مستودع GitHub غير صحيحة، مثال: zozoaooc/warshat-almarkaz")
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"WarshatAlMarkaz/{current}",
    })
    open_fn = opener or (lambda r: urllib.request.urlopen(r, timeout=15))
    with open_fn(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    tag = data.get("tag_name", "")
    if parse_version(tag) <= parse_version(current):
        return None
    exe = sha_asset = None
    for asset in data.get("assets", []):
        name = asset.get("name", "")
        if name.lower().endswith(".exe"):
            exe = asset
        elif name.lower().endswith(".sha256"):
            sha_asset = asset
    if not exe:
        raise ValueError("وجدت إصداراً جديداً لكن بلا ملف تثبيت exe")
    return {
        "version": tag.lstrip("vV"),
        "notes": data.get("body", "") or "",
        "exe_url": exe["browser_download_url"],
        "exe_name": exe["name"],
        "sha256_url": sha_asset["browser_download_url"] if sha_asset else "",
        "digest": exe.get("digest", "") or "",   # sha256:... من GitHub نفسه
        "size": exe.get("size", 0) or 0,
    }


def download_and_verify(update: dict, dest_dir: Path, opener=None, progress=None) -> Path:
    """ينزّل المثبّت ويتحقق SHA-256؛ عند الفشل يُحذف ولا يُشغَّل شيء."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / update["exe_name"]
    open_fn = opener or (lambda r: urllib.request.urlopen(r, timeout=120))

    def fetch(url):
        req = urllib.request.Request(url, headers={"User-Agent": "WarshatAlMarkaz"})
        with open_fn(req) as resp:
            return resp.read()

    expected = ""
    if update.get("sha256_url"):
        text = fetch(update["sha256_url"]).decode("utf-8", "ignore")
        m = re.search(r"[0-9a-fA-F]{64}", text)
        expected = m.group(0).lower() if m else ""
    if not expected and update.get("digest", "").startswith("sha256:"):
        expected = update["digest"].split(":", 1)[1].lower()
    if not expected:
        raise ValueError("لا يوجد SHA-256 للإصدار، أُلغي التحديث حفاظاً على الأمان")
    req = urllib.request.Request(update["exe_url"],
                                 headers={"User-Agent": "WarshatAlMarkaz"})
    chunks, done = [], 0
    with open_fn(req) as resp:
        headers = getattr(resp, "headers", None) or {}
        total = int(headers.get("Content-Length") or update.get("size") or 0)
        while True:
            chunk = resp.read(262144)
            if not chunk:
                break
            chunks.append(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    data = b"".join(chunks)
    actual = hashlib.sha256(data).hexdigest()
    if not hmac.compare_digest(actual, expected):
        raise ValueError("بصمة SHA-256 غير مطابقة، الملف تالف أو مبدّل وأُلغي التحديث")
    dest.write_bytes(data)
    return dest
