"""تشغيل الواجهة فعلياً (offscreen) ولقطات + طباعة PDF للتحقق من العربية."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["WARSHAT_DATA_DIR"] = tempfile.mkdtemp(prefix="warshat-ui-")

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication

from app import core, ui
from app.core import Store

app = QApplication(sys.argv)
app.setLayoutDirection(Qt.RightToLeft)
store = Store()
app.setStyleSheet(ui.style("light"))

# بيانات عرض مطابقة للتصميم المعتمد
samples = [
    ("محمد العتيبي", "0550123456", "التكييف", "أحمد", "مكيف سبليت 18 وحدة", "لا يبرد"),
    ("سارة القحطاني", "0550987654", "التبريد", "خالد", "ثلاجة بابين", "لا تجمّد"),
    ("عبدالله الشمري", "0550111000", "الغسالات", "فهد", "غسالة أوتوماتيك", "لا تعصر"),
    ("نورة الدوسري", "0550222000", "الأجهزة الصغيرة", "رامي", "ميكروويف", "لا يسخّن"),
]
ids = []
for name, phone, dept, mgr, item, fault in samples:
    t = store.create_ticket(name=name, phone=phone, department=dept, manager=mgr,
                            item=item, fault=fault, accessories="ريموت",
                            expected_at="2020-01-01T18:00:00",
                            estimated_cost=350, deposit=100)
    ids.append(t["id"])
store.suspend(ids[1], "بانتظار قطعة غيار")
store.complete_repair(ids[2], "تبديل مضخة التصريف", 300)
store.fail_repair(ids[3], "غير قابلة للإصلاح")

window = ui.MainWindow(store)
window.resize(1420, 920)
window.show()
app.processEvents()
out = Path(__file__).resolve().parent.parent / "screenshots"
out.mkdir(exist_ok=True)
window.grab().save(str(out / "main.png"))
print("✔ الشاشة الرئيسية اشتغلت، صفوف الجدول:", window.table.rowCount())
assert window.table.rowCount() == 4
assert "أزهار الربيع مول" in window.subtitle.text()

card = ui.TicketDialog(store, ids[0], window)
card.show()
app.processEvents()
card.grab().save(str(out / "ticket.png"))
print("✔ بطاقة القطعة اشتغلت")
card.close()

intake = ui.IntakeDialog(store, window)
intake.phone.setText("0550123456")
intake._lookup_phone()
assert intake.name.text() == "محمد العتيبي"
assert intake.history.count() == 1
intake.show()
app.processEvents()
intake.grab().save(str(out / "intake.png"))
print("✔ استلام جديد + تعبئة الاسم والتاريخ من الهاتف")
intake.close()

settings = ui.SettingsDialog(store, window, window)
settings.show()
app.processEvents()
settings.grab().save(str(out / "settings.png"))
print("✔ الإعدادات اشتغلت")
settings.close()

# طباعة فعلية إلى PDF: نسختا الفاتورة A4 + حرارية
ticket = store.get_ticket(ids[0])
for name, thermal in [("invoice-a4", False), ("invoice-thermal", True)]:
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(out / f"{name}.pdf"))
    if thermal:
        from PySide6.QtCore import QSizeF, QMarginsF
        printer.setPageSize(QPageSize(QSizeF(80, 400), QPageSize.Millimeter))
        printer.setPageMargins(QMarginsF(4, 4, 4, 4), QPageLayout.Millimeter)
    else:
        printer.setPageSize(QPageSize(QPageSize.A4))
    combined = '<div style="page-break-after:always"></div>'.join(
        core.invoice_html(store, ticket, copy, thermal)
        for copy in ("customer", "manager"))
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 11))
    doc.setDocumentMargin(0)
    doc.setHtml(combined)
    doc.setPageSize(printer.pageRect(QPrinter.Point).size())
    doc.print_(printer)
    size = (out / f"{name}.pdf").stat().st_size
    print(f"✔ طباعة {name}.pdf بحجم {size} بايت")
    assert size > 5000

# الوضع الداكن
app.setStyleSheet(ui.style("dark"))
window.refresh()
app.processEvents()
window.grab().save(str(out / "main-dark.png"))
print("✔ الوضع الداكن اشتغل")
print("كل اختبارات الواجهة ناجحة")
