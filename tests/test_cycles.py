"""اختبار الدورتين كاملتين والطباعة والنسخ والتحديث — بلا واجهة."""
import hashlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["WARSHAT_DATA_DIR"] = tempfile.mkdtemp(prefix="warshat-test-")

from app import core
from app.core import Store, IN_REPAIR, SUSPENDED, READY, FAILED, DELIVERED

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("✔ " if cond else "✖ ") + name)
    assert cond, name


store = Store()
check("اسم الشركة الافتراضي أزهار الربيع مول",
      store.get_setting("company_name") == "أزهار الربيع مول")

# ------------------------------------------------ الدورة الأولى: تمت الصيانة
t1 = store.create_ticket(
    name="محمد العتيبي", phone="0550123456", department="التكييف", manager="أحمد",
    item="مكيف سبليت 18 وحدة", brand_model="سامسونج", serial="SN-88412077",
    fault="لا يبرد", accessories="ريموت وقاعدة جدارية",
    expected_at="2020-01-01T18:00:00", estimated_cost=350, deposit=100,
    internal_notes="فحص ضغط الغاز أولاً")
check("رقم فاتورة تلقائي EC-YYYY-00001",
      t1["invoice_no"].startswith("EC-") and t1["invoice_no"].endswith("-00001"))
check("الحالة قيد الصيانة", t1["status"] == IN_REPAIR)
check("متأخرة تظهر في التنبيه", any(t["id"] == t1["id"] for t in store.overdue()))
check("بحث بالهاتف", store.search("0550123456")[0]["id"] == t1["id"])
check("بحث برقم الفاتورة", store.get_by_invoice(t1["invoice_no"].lower())["id"] == t1["id"])
check("الزبون معروف من رقمه", store.customer_by_phone("966550123456")["name"] == "محمد العتيبي")

store.suspend(t1["id"], "بانتظار قطعة غيار", "2026-12-31T10:00:00")
check("تعليق مع السبب والمتابعة",
      store.get_ticket(t1["id"])["status"] == SUSPENDED)
store.resume(t1["id"])
check("استئناف الصيانة", store.get_ticket(t1["id"])["status"] == IN_REPAIR)

store.complete_repair(t1["id"], "تبديل مروحة وشحن غاز", 400)
t1 = store.get_ticket(t1["id"])
check("جاهز للتسليم بعد الإصلاح", t1["status"] == READY)
check("المتبقي 300 بعد عربون 100", store.remaining(t1) == 300)

try:
    store.deliver(t1["id"], "محمد", money_confirmed=False, accessories_confirmed=True)
    check("لا تسليم بلا تأكيد المبلغ", False)
except ValueError:
    check("لا تسليم بلا تأكيد المبلغ", True)

store.deliver(t1["id"], "محمد العتيبي", True, True)
t1 = store.get_ticket(t1["id"])
check("تم التسليم وأُغلقت", t1["status"] == DELIVERED and t1["collected"] == 300)
try:
    store.deliver(t1["id"], "محمد", True, True)
    check("لا تسليم مرتين", False)
except ValueError:
    check("لا تسليم مرتين", True)

store.set_manager_password("1234")
try:
    store.undo_delivery(t1["id"], "خطأ", "سبب")
    check("تراجع بكلمة مرور خاطئة مرفوض", False)
except ValueError:
    check("تراجع بكلمة مرور خاطئة مرفوض", True)
store.undo_delivery(t1["id"], "1234", "سُلّمت بالخطأ")
check("تراجع المدير يعيدها جاهزة", store.get_ticket(t1["id"])["status"] == READY)
check("سبب التراجع مسجل", any(e["kind"] == "delivery_undone"
                               for e in store.events(t1["id"])))
store.deliver(t1["id"], "محمد العتيبي", True, True)
check("تسليم ثانٍ بعد التراجع يعمل", store.get_ticket(t1["id"])["status"] == DELIVERED)

# ------------------------------------------------ الدورة الثانية: لم تتم الصيانة
t2 = store.create_ticket(
    name="سارة القحطاني", phone="0550987654", department="التبريد",
    item="ثلاجة بابين", fault="لا تجمّد", accessories="",
    estimated_cost=200, deposit=50)
check("رقم فاتورة لا يتكرر", t2["invoice_no"].endswith("-00002"))
store.fail_repair(t2["id"], "لا توجد قطعة غيار", "الكمبروسر غير متوفر")
t2 = store.get_ticket(t2["id"])
check("لم تتم الصيانة بانتظار الإرجاع", t2["status"] == FAILED)
check("العربون يُعاد كاملاً", store.remaining(t2) == -50)
html_failed = core.invoice_html(store, t2, "manager")
check("علامة لم تتم الصيانة واضحة في الفاتورة", "لم تتم الصيانة" in html_failed)
store.deliver(t2["id"], "سارة القحطاني", True, True)
check("تسليم التي لم تتم صيانتها", store.get_ticket(t2["id"])["status"] == DELIVERED)

# ------------------------------------------------ الإلزامي والملخص
try:
    store.create_ticket(name="", phone="0550", department="", item="", fault="")
    check("رفض الناقص الإلزامي", False)
except ValueError:
    check("رفض الناقص الإلزامي", True)
s = store.daily_summary()
check("ملخص يومي: مستلم 2 ومسلّم 2", s["received"] == 2 and s["delivered"] == 2)
check("مقبوض اليوم 100+300+50-50=400", s["collected"] == 400)
check("عدّادات الحالات", store.counts()[DELIVERED] == 2)
check("تاريخ صيانات الزبون", len(store.customer_history("0550123456")) == 1)

# ------------------------------------------------ الباركود والفاتورة
bits = core.code128_modules("EC-2026-00001")
check("باركود Code128 يبدأ وينتهي صحيحاً", bits.startswith("11010010000")
      and bits.endswith("1100011101011"))
png = core.barcode_png_bytes("EC-2026-00001")
check("PNG باركود سليم", png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 200)
mgr_html = core.invoice_html(store, store.get_ticket(t1["id"]), "manager")
check("نسخة مسؤول القسم فقط بلا شروط ولا كلفة ولا عربون",
      "نسخة مسؤول القسم" in mgr_html and "الشروط" not in mgr_html
      and "العربون" not in mgr_html and "الكلفة" not in mgr_html)
check("نسخة المسؤول فيها التفاصيل الفنية والملاحظات وتوقيعه",
      "فحص ضغط الغاز" in mgr_html and "تبديل مروحة" in mgr_html
      and "توقيع مسؤول القسم" in mgr_html)
check("اسم أزهار الربيع مول في الفاتورة", "أزهار الربيع مول" in mgr_html)
check("بحث الباركود بلوحة عربية يجد الفاتورة",
      store.get_by_invoice("ئ}-2026-00001")["id"] == t1["id"])
manual = store.create_ticket(name="يدوي", phone="0551112222", department="الكهربائيات",
                             item="غسالة", fault="تسرب", invoice_no="INV-777")
check("رقم فاتورة يدوي من المستلم", manual["invoice_no"] == "INV-777")
try:
    store.create_ticket(name="مكرر", phone="0551113333", department="الكهربائيات",
                        item="غسالة", fault="تسرب", invoice_no="INV-777")
    dup_ok = False
except ValueError:
    dup_ok = True
check("رقم فاتورة يدوي مكرر مرفوض", dup_ok)
thermal = core.invoice_html(store, store.get_ticket(t1["id"]), "manager", thermal=True)
check("نسخة حرارية بعرض ثابت 190", "width=\"190\"" in thermal)
receipt = core.invoice_html(store, store.get_ticket(t1["id"]), "manager",
                            delivery_receipt=True)
check("وصل تسليم بمكان توقيع", "وصل تسليم" in receipt and "توقيع المستلم" in receipt)
wa = core.whatsapp_url(store, store.get_ticket(t2["id"]))
check("رابط واتساب برقم دولي ورسالة", wa.startswith("https://wa.me/966550987654?text="))

# ------------------------------------------------ النسخ والاسترجاع
backup = core.make_backup(store, reason="test")
check("نسخة احتياطية أُنشئت", backup.exists())
store.create_ticket(name="زبون مؤقت", phone="0550111222", department="الكهربائيات",
                    item="مروحة", fault="لا تعمل")
check("قبل الاسترجاع 4 فواتير", sum(store.counts().values()) == 4)
safety = core.restore_backup(store, backup)
check("استرجاع يعيد 3 فواتير", sum(store.counts().values()) == 3)
check("نسخة ما قبل الاسترجاع محفوظة", safety.exists())
for i in range(35):
    core.make_backup(store, reason=f"prune{i}")
check("الاحتفاظ بآخر 30 نسخة فقط", len(core.list_backups(store)) == 30)

# ------------------------------------------------ التحديث عبر GitHub (محاكاة)
fake_exe = b"MZ-fake-installer"
digest = hashlib.sha256(fake_exe).hexdigest()
release = {
    "tag_name": "v9.9.9", "body": "تحسينات",
    "assets": [
        {"name": "WarshatAlMarkaz-Setup-9.9.9.exe",
         "browser_download_url": "https://example.test/setup.exe",
         "digest": f"sha256:{digest}"},
        {"name": "WarshatAlMarkaz-Setup-9.9.9.exe.sha256",
         "browser_download_url": "https://example.test/setup.exe.sha256"},
    ],
}


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_open(req):
    url = req.full_url
    if url.endswith("/releases/latest"):
        return FakeResp(json.dumps(release).encode())
    if url.endswith(".sha256"):
        return FakeResp(f"{digest}  WarshatAlMarkaz-Setup-9.9.9.exe".encode())
    return FakeResp(fake_exe)


update = core.check_update("zozoaooc/warshat-almarkaz", current="1.0.0", opener=fake_open)
check("فحص تحديث يجد الإصدار الجديد", update and update["version"] == "9.9.9")
check("لا تحديث إن كان الحالي أحدث",
      core.check_update("zozoaooc/warshat-almarkaz", current="9.9.9",
                        opener=fake_open) is None)
dest = core.download_and_verify(update, Path(tempfile.mkdtemp()), opener=fake_open)
check("تنزيل وتحقق SHA-256 ناجح", dest.read_bytes() == fake_exe)
bad = dict(update, sha256_url="", digest="sha256:" + "0" * 64)
try:
    core.download_and_verify(bad, Path(tempfile.mkdtemp()), opener=fake_open)
    check("بصمة خاطئة تُلغي التحديث", False)
except ValueError:
    check("بصمة خاطئة تُلغي التحديث", True)

print(f"\nالنتيجة: {sum(1 for _, ok in PASS if ok)}/{len(PASS)} ناجح")
