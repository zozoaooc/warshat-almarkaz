"""واجهة ورشة المركز — PySide6، عربية RTL، بالتصميم المعتمد."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QDateTime, QThread, Signal, QTimer
from PySide6.QtGui import QFont, QPixmap, QShortcut, QKeySequence
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDoubleSpinBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox, QPushButton,
    QPlainTextEdit, QProgressBar, QScrollArea, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)
from PySide6.QtGui import QTextDocument
from PySide6.QtCore import QSizeF
from PySide6.QtGui import QPageSize, QPageLayout
from PySide6.QtCore import QMarginsF

from . import APP_NAME, __version__
from . import core
from .core import (Store, STATUS_AR, STATUS_COLOR, IN_REPAIR, SUSPENDED, READY,
                   FAILED, DELIVERED, FAIL_REASONS, money)


def beep_success():
    try:
        if sys.platform.startswith("win"):
            import winsound
            winsound.MessageBeep(winsound.MB_OK)
        else:
            QApplication.beep()
    except Exception:
        pass


def style(theme: str) -> str:
    dark = theme == "dark"
    bg = "#0f172a" if dark else "#f4f7fb"
    card = "#1e293b" if dark else "#ffffff"
    ink = "#f1f5f9" if dark else "#1f2937"
    mut = "#94a3b8" if dark else "#64748b"
    line = "#334155" if dark else "#dbe3ee"
    field = "#0b1220" if dark else "#ffffff"
    return f"""
    QWidget {{ background:{bg}; color:{ink}; font-family:'Segoe UI',Tahoma,Arial;
               font-size:15px; }}
    QDialog, QMainWindow {{ background:{bg}; }}
    QLabel {{ background:transparent; }}
    QLabel#muted {{ color:{mut}; }}
    QLabel#title {{ font-size:26px; font-weight:bold; color:white; }}
    QLabel#subtitle {{ color:#bfdbfe; font-size:14px; }}
    QWidget#header {{ background:#12355b; }}
    QWidget#header QLabel {{ background:transparent; }}
    QFrame#card {{ background:{card}; border:1px solid {line}; border-radius:16px; }}
    QLineEdit, QComboBox, QDoubleSpinBox, QDateTimeEdit, QPlainTextEdit, QListWidget {{
        background:{field}; color:{ink}; border:1px solid {line};
        border-radius:10px; padding:8px 10px; min-height:22px; }}
    QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
        border:2px solid #009688; }}
    QPushButton {{ background:{card}; color:{ink}; border:1px solid {line};
        border-radius:12px; padding:10px 16px; font-weight:bold; }}
    QPushButton:hover {{ border-color:#009688; }}
    QPushButton#primary {{ background:#009688; color:white; border:none;
        font-size:22px; border-radius:16px; padding:16px; }}
    QPushButton#primary:hover {{ background:#00796b; }}
    QPushButton#settings {{ background:#1e4a78; color:white; border:none; }}
    QPushButton.action {{ color:white; border:none; font-size:19px;
        border-radius:16px; padding:18px 10px; }}
    QTableWidget {{ background:{card}; border:1px solid {line}; border-radius:16px;
        gridline-color:{line}; selection-background-color:#ccfbf1;
        selection-color:#134e4a; }}
    QHeaderView::section {{ background:{card}; color:{mut}; border:none;
        border-bottom:2px solid {line}; padding:10px; font-weight:bold; }}
    QTableWidget::item {{ padding:8px; }}
    QPushButton#alert {{ background:#fff7ed; color:#9a3412; border:1px solid #fdba74;
        border-radius:14px; text-align:right; padding:14px 18px; font-size:17px; }}
    QLabel#toast {{ background:#14532d; color:white; border-radius:14px;
        padding:14px 22px; font-size:17px; font-weight:bold; }}
    QTabWidget::pane {{ border:1px solid {line}; border-radius:12px; background:{card}; }}
    QTabBar::tab {{ background:{card}; color:{mut}; padding:10px 18px;
        border:1px solid {line}; border-bottom:none;
        border-top-left-radius:10px; border-top-right-radius:10px; }}
    QTabBar::tab:selected {{ color:#009688; font-weight:bold; }}
    QScrollArea {{ border:none; }}
    """


# ---------------------------------------------------------------- الطباعة
def print_pages(parent, store: Store, pages_html: list[str], thermal: bool) -> bool:
    printer = QPrinter(QPrinter.HighResolution)
    if thermal:
        printer.setPageSize(QPageSize(QSizeF(80, 400), QPageSize.Millimeter))
        printer.setPageMargins(QMarginsF(4, 4, 4, 4), QPageLayout.Millimeter)
    else:
        printer.setPageSize(QPageSize(QPageSize.A4))
        printer.setPageMargins(QMarginsF(8, 8, 8, 8), QPageLayout.Millimeter)
    if not printer.printerName():
        dlg = QPrintDialog(printer, parent)
        if dlg.exec() != QDialog.Accepted:
            return False
    # كل نسخة مستند HTML كامل؛ دمجها كما هي يُسقط فاصل الصفحات فتنقسم
    # ترويسة النسخة الثانية على الصفحة الأولى. نستخرج جسم كل نسخة وندمجه
    # في مستند واحد بفاصل صفحة صريح.
    fragments = []
    for page in pages_html:
        m = re.search(r"<body>(.*)</body>", page, re.S)
        fragments.append(m.group(1) if m else page)
    combined = ('<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8">'
                "<style>body{font-family:'Segoe UI',Tahoma,Arial,sans-serif;"
                f"font-size:{9 if thermal else 10}pt;"
                "color:#1f2937;line-height:1.15}table{border-collapse:collapse}</style></head><body>"
                + '<p style="page-break-before:always"></p>'.join(fragments)
                + "</body></html>")
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 11))
    doc.setDocumentMargin(0)
    doc.setHtml(combined)
    doc.setPageSize(printer.pageRect(QPrinter.Point).size())
    doc.print_(printer)
    return True


def print_invoice(parent, store: Store, ticket: dict) -> bool:
    thermal = store.get_setting("printer_kind") == "thermal80"
    pages = [core.invoice_html(store, ticket, "customer", thermal),
             core.invoice_html(store, ticket, "manager", thermal)]
    return print_pages(parent, store, pages, thermal)


def print_delivery_receipt(parent, store: Store, ticket: dict) -> bool:
    thermal = store.get_setting("printer_kind") == "thermal80"
    page = core.invoice_html(store, ticket, "customer", thermal, delivery_receipt=True)
    return print_pages(parent, store, [page], thermal)


def err(parent, exc):
    QMessageBox.warning(parent, APP_NAME, str(exc))


# ---------------------------------------------------------------- حوارات الإجراءات
class CompleteDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("تمت الصيانة")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("ما الذي تم إصلاحه؟"))
        self.done = QPlainTextEdit()
        self.done.setPlaceholderText("مثال: تبديل مروحة الوحدة الخارجية وشحن غاز")
        lay.addWidget(self.done)
        form = QFormLayout()
        self.cost = QDoubleSpinBox()
        self.cost.setRange(0, 1_000_000)
        self.cost.setSuffix(" ر.س")
        form.addRow("الكلفة النهائية", self.cost)
        lay.addLayout(form)
        btn = QPushButton("✔ تأكيد: جاهز للتسليم")
        btn.setStyleSheet("background:#16a34a;color:white;border:none;"
                          "font-size:18px;border-radius:14px;padding:14px")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn)


class FailDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("لم تتم الصيانة")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("سبب عدم إتمام الصيانة"))
        self.reason = QComboBox()
        self.reason.addItems(FAIL_REASONS)
        lay.addWidget(self.reason)
        lay.addWidget(QLabel("تفاصيل إضافية (اختياري)"))
        self.note = QLineEdit()
        lay.addWidget(self.note)
        btn = QPushButton("✖ تأكيد: بانتظار إرجاعها للزبون")
        btn.setStyleSheet("background:#dc2626;color:white;border:none;"
                          "font-size:18px;border-radius:14px;padding:14px")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn)


class SuspendDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("تعليق الصيانة")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("سبب التعليق"))
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("مثال: بانتظار قطعة غيار من المورد")
        lay.addWidget(self.reason)
        form = QFormLayout()
        self.followup = QDateTimeEdit(QDateTime.currentDateTime().addDays(2))
        self.followup.setCalendarPopup(True)
        self.followup.setDisplayFormat("yyyy-MM-dd hh:mm AP")
        form.addRow("موعد المتابعة", self.followup)
        lay.addLayout(form)
        btn = QPushButton("⏸ تعليق")
        btn.setStyleSheet("background:#ea7814;color:white;border:none;"
                          "font-size:18px;border-radius:14px;padding:14px")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn)


class DeliveryDialog(QDialog):
    def __init__(self, store: Store, ticket: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("تأكيد التسليم للعميل")
        self.setMinimumWidth(500)
        lay = QVBoxLayout(self)
        failed = ticket["status"] == FAILED
        if failed:
            banner = QLabel("لم تتم الصيانة")
            banner.setAlignment(Qt.AlignCenter)
            banner.setStyleSheet("background:#dc2626;color:white;font-size:22px;"
                                 "font-weight:bold;border-radius:12px;padding:12px")
            lay.addWidget(banner)
        due = store.remaining(ticket)
        result = "لم تتم الصيانة" if failed else "تمت الصيانة"
        info = QLabel(
            f"الزبون: <b>{ticket['customer_name']}</b><br>"
            f"القطعة: <b>{ticket['item']}</b><br>"
            f"نتيجة الصيانة: <b>{result}</b><br>"
            + (f"المبلغ المتبقي: <b>{money(due)}</b>" if due >= 0
               else f"يُعاد للزبون من العربون: <b>{money(-due)}</b>"))
        info.setStyleSheet("font-size:17px;line-height:1.6")
        lay.addWidget(info)
        form = QFormLayout()
        self.receiver = QLineEdit()
        self.receiver.setPlaceholderText("اسم من استلم القطعة")
        form.addRow("اسم المستلم *", self.receiver)
        lay.addLayout(form)
        self.money_ok = QCheckBox("استلمت المبلغ" if due > 0 else "لا مبلغ متبقٍ، أو أعدت العربون")
        self.acc_ok = QCheckBox("أرجعت الملحقات: " + (ticket["accessories"] or "لا ملحقات"))
        if not ticket["accessories"]:
            self.acc_ok.setChecked(True)
            self.acc_ok.setEnabled(False)
        lay.addWidget(self.money_ok)
        lay.addWidget(self.acc_ok)
        btn = QPushButton("📦 تأكيد التسليم وطباعة الوصل")
        btn.setStyleSheet("background:#12355b;color:white;border:none;"
                          "font-size:19px;border-radius:14px;padding:16px")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn)


class UndoDeliveryDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("التراجع عن التسليم — للمدير فقط")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow("كلمة مرور المدير", self.password)
        self.reason = QLineEdit()
        form.addRow("سبب التراجع", self.reason)
        lay.addLayout(form)
        btn = QPushButton("تأكيد التراجع")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn)


# ---------------------------------------------------------------- استلام جديد
class IntakeDialog(QDialog):
    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self.ticket = None
        self.photo_path = ""
        self.setWindowTitle("استلام جديد")
        self.resize(920, 900)
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setSpacing(8)

        def field(label, widget, row, col, required=False):
            lab = QLabel(label + (" *" if required else ""))
            if required:
                lab.setStyleSheet("font-weight:bold")
            grid.addWidget(lab, row * 2, col)
            grid.addWidget(widget, row * 2 + 1, col)

        self.name = QLineEdit()
        self.phone = QLineEdit()
        self.phone.setPlaceholderText("05xxxxxxxx")
        self.phone.editingFinished.connect(self._lookup_phone)
        self.department = QComboBox()
        self.department.addItems(store.departments())
        self.department.currentTextChanged.connect(self._fill_manager)
        self.manager = QLineEdit()
        self.item = QLineEdit()
        self.brand = QLineEdit()
        self.serial = QLineEdit()
        self.fault = QLineEdit()
        self.accessories = QLineEdit()
        self.accessories.setPlaceholderText("مثال: ريموت، شاحن، قاعدة")
        self.expected = QDateTimeEdit(QDateTime.currentDateTime().addDays(1))
        self.expected.setCalendarPopup(True)
        self.expected.setDisplayFormat("yyyy-MM-dd hh:mm AP")
        self.estimated = QDoubleSpinBox()
        self.estimated.setRange(0, 1_000_000)
        self.estimated.setSuffix(" ر.س")
        self.deposit = QDoubleSpinBox()
        self.deposit.setRange(0, 1_000_000)
        self.deposit.setSuffix(" ر.س")
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("لا تظهر في نسخة الزبون")

        field("اسم الزبون", self.name, 0, 0, True)
        field("الهاتف", self.phone, 0, 1, True)
        field("القسم", self.department, 1, 0, True)
        field("مسؤول القسم", self.manager, 1, 1)
        field("القطعة", self.item, 2, 0, True)
        field("الماركة / الموديل", self.brand, 2, 1)
        field("الرقم التسلسلي", self.serial, 3, 0)
        field("العطل", self.fault, 3, 1, True)
        field("الملحقات", self.accessories, 4, 0)
        field("موعد التسليم المتوقع", self.expected, 4, 1)
        field("الكلفة التقديرية", self.estimated, 5, 0)
        field("العربون", self.deposit, 5, 1)
        field("ملاحظات داخلية", self.notes, 6, 0)

        photo_box = QVBoxLayout()
        self.photo_label = QLabel("لا صورة")
        self.photo_label.setObjectName("muted")
        self.photo_label.setAlignment(Qt.AlignCenter)
        self.photo_label.setMinimumHeight(56)
        photo_btn = QPushButton("📷 صورة للقطعة (اختياري)")
        photo_btn.clicked.connect(self._pick_photo)
        photo_box.addWidget(self.photo_label)
        photo_box.addWidget(photo_btn)
        grid.addWidget(QLabel("صورة القطعة"), 12, 1)
        holder = QWidget()
        holder.setLayout(photo_box)
        grid.addWidget(holder, 13, 1)

        self.history = QListWidget()
        self.history.setMaximumHeight(84)
        grid.addWidget(QLabel("صيانات سابقة لهذا الرقم"), 14, 0, 1, 2)
        grid.addWidget(self.history, 15, 0, 1, 2)
        scroll.setWidget(body)
        outer.addWidget(scroll)

        save = QPushButton("حفظ وطباعة")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        outer.addWidget(save)
        self._fill_manager(self.department.currentText())
        self.name.setFocus()

    def _fill_manager(self, department):
        mgr = self.store.managers().get(department, "")
        if mgr:
            self.manager.setText(mgr)

    def _lookup_phone(self):
        cust = self.store.customer_by_phone(self.phone.text())
        self.history.clear()
        if cust:
            if not self.name.text().strip():
                self.name.setText(cust["name"])
            for t in self.store.customer_history(self.phone.text()):
                self.history.addItem(
                    f"{t['invoice_no']} — {t['item']} — {STATUS_AR[t['status']]} — "
                    f"{core._fmt_dt(t['received_at'])}")
            if self.history.count():
                beep_success()

    def _pick_photo(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "اختر صورة القطعة", "", "صور (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self.photo_path = path
            pix = QPixmap(path)
            if not pix.isNull():
                self.photo_label.setPixmap(pix.scaled(
                    260, 120, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _save(self):
        try:
            self.ticket = self.store.create_ticket(
                name=self.name.text(), phone=self.phone.text(),
                department=self.department.currentText(), manager=self.manager.text(),
                item=self.item.text(), brand_model=self.brand.text(),
                serial=self.serial.text(), fault=self.fault.text(),
                accessories=self.accessories.text(), photo_path=self.photo_path,
                expected_at=self.expected.dateTime().toString("yyyy-MM-ddTHH:mm:ss"),
                estimated_cost=self.estimated.value(), deposit=self.deposit.value(),
                internal_notes=self.notes.text())
        except ValueError as exc:
            err(self, exc)
            return
        beep_success()
        try:
            print_invoice(self, self.store, self.ticket)
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME,
                                f"حُفظت الفاتورة {self.ticket['invoice_no']} "
                                f"لكن تعذّرت الطباعة: {exc}")
        self.accept()


# ---------------------------------------------------------------- بطاقة القطعة
class TicketDialog(QDialog):
    def __init__(self, store: Store, ticket_id: int, parent=None):
        super().__init__(parent)
        self.store = store
        self.ticket_id = ticket_id
        self.changed = False
        self.resize(1180, 820)
        self._build()

    def _build(self):
        t = self.store.get_ticket(self.ticket_id)
        self.ticket = t
        self.setWindowTitle(f"بطاقة القطعة — {t['invoice_no']}")
        old = self.layout()
        if old:
            QWidget().setLayout(old)
        lay = QVBoxLayout(self)

        head = QHBoxLayout()
        title = QLabel("بطاقة القطعة")
        title.setStyleSheet("font-size:26px;font-weight:bold")
        head.addWidget(title)
        head.addStretch()
        pill = QLabel(STATUS_AR[t["status"]])
        pill.setStyleSheet(f"background:{STATUS_COLOR[t['status']]};color:white;"
                           "border-radius:14px;padding:8px 20px;font-weight:bold")
        head.addWidget(pill)
        inv = QLabel(t["invoice_no"])
        inv.setStyleSheet("font-size:20px;font-weight:bold")
        head.addWidget(inv)
        lay.addLayout(head)

        if t["status"] == FAILED:
            banner = QLabel("لم تتم الصيانة — بانتظار إرجاعها للزبون")
            banner.setAlignment(Qt.AlignCenter)
            banner.setStyleSheet("background:#dc2626;color:white;font-size:20px;"
                                 "font-weight:bold;border-radius:12px;padding:12px")
            lay.addWidget(banner)
        if t["status"] == SUSPENDED:
            banner = QLabel(f"معلّقة: {t['suspend_reason']}"
                            + (f" — المتابعة {core._fmt_dt(t['followup_at'])}"
                               if t["followup_at"] else ""))
            banner.setAlignment(Qt.AlignCenter)
            banner.setStyleSheet("background:#fff7ed;color:#9a3412;font-size:17px;"
                                 "font-weight:bold;border-radius:12px;padding:10px")
            lay.addWidget(banner)

        lay.addWidget(self._timeline(t))

        middle = QHBoxLayout()
        details = QFrame()
        details.setObjectName("card")
        form = QFormLayout(details)
        due = self.store.remaining(t)
        rows = [
            ("الزبون", t["customer_name"]), ("الهاتف", t["customer_phone"]),
            ("القسم والمسؤول", t["department"] + (f"، {t['manager']}" if t["manager"] else "")),
            ("القطعة", t["item"] + (f" — {t['brand_model']}" if t["brand_model"] else "")),
            ("الرقم التسلسلي", t["serial"] or "—"), ("العطل", t["fault"]),
            ("الملحقات", t["accessories"] or "—"),
            ("الاستلام", core._fmt_dt(t["received_at"])),
            ("موعد التسليم", core._fmt_dt(t["expected_at"])),
            ("الكلفة التقديرية", money(t["estimated_cost"])),
            ("العربون", money(t["deposit"])),
        ]
        if t["final_cost"] is not None:
            rows.append(("الكلفة النهائية", money(t["final_cost"])))
            rows.append(("المتبقي" if due >= 0 else "يُعاد للزبون", money(abs(due))))
        if t["repair_done"]:
            rows.append(("ما تم إصلاحه", t["repair_done"]))
        if t["fail_reason"]:
            rows.append(("سبب عدم الإتمام", t["fail_reason"]))
        if t["internal_notes"]:
            rows.append(("ملاحظات داخلية", t["internal_notes"]))
        if t["receiver_name"]:
            rows.append(("المستلم", t["receiver_name"]))
        for label, value in rows:
            lab = QLabel(label)
            lab.setObjectName("muted")
            text = str(value)
            if text[:1].isdigit() or text == "—":
                text = "\u200f" + text  # يبقي الأرقام بجانب العنوان يميناً
            val = QLabel(text)
            val.setWordWrap(True)
            val.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
            form.addRow(lab, val)
        middle.addWidget(details, 3)

        photo_card = QFrame()
        photo_card.setObjectName("card")
        pv = QVBoxLayout(photo_card)
        photo = QLabel("لا صورة للقطعة")
        photo.setObjectName("muted")
        photo.setAlignment(Qt.AlignCenter)
        if t["photo_path"] and Path(t["photo_path"]).exists():
            pix = QPixmap(t["photo_path"])
            if not pix.isNull():
                photo.setPixmap(pix.scaled(340, 300, Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation))
                photo.setToolTip("صورة القطعة عند الاستلام")
        pv.addWidget(photo)
        cap = QLabel("صورة القطعة عند الاستلام")
        cap.setObjectName("muted")
        cap.setAlignment(Qt.AlignCenter)
        pv.addWidget(cap)
        middle.addWidget(photo_card, 2)
        lay.addLayout(middle, 1)

        actions = QHBoxLayout()
        st = t["status"]
        if st in (IN_REPAIR, SUSPENDED):
            actions.addWidget(self._action("✔ تمت الصيانة", "#16a34a", self._complete), 3)
            actions.addWidget(self._action("✖ لم تتم الصيانة", "#dc2626", self._fail), 2)
        if st == IN_REPAIR:
            actions.addWidget(self._action("⏸ تعليق", "#ea7814", self._suspend), 1)
        if st == SUSPENDED:
            actions.addWidget(self._action("▶ استئناف الصيانة", "#2563eb", self._resume), 2)
        if st in (READY, FAILED):
            actions.addWidget(self._action("📦 تأكيد التسليم للعميل", "#12355b",
                                           self._deliver), 3)
        if st == DELIVERED:
            actions.addWidget(self._action("↩ التراجع عن التسليم (المدير)", "#64748b",
                                           self._undo), 2)
        wa = self._action("إبلاغ الزبون واتساب", "#25d366", self._whatsapp)
        actions.addWidget(wa, 2)
        reprint = QPushButton("🖨 طباعة الفاتورة")
        reprint.clicked.connect(lambda: print_invoice(self, self.store, self.ticket))
        actions.addWidget(reprint, 1)
        lay.addLayout(actions)

    def _action(self, text, color, slot):
        btn = QPushButton(text)
        btn.setProperty("class", "action")
        btn.setStyleSheet(f"background:{color};color:white;border:none;"
                          "font-size:19px;border-radius:16px;padding:18px 10px;"
                          "font-weight:bold")
        btn.clicked.connect(slot)
        return btn

    def _timeline(self, t):
        events = self.store.events(t["id"])
        at = {}
        for e in events:
            at.setdefault(e["kind"], e["at"])
        stages = [
            ("الاستلام", t["received_at"], True),
            ("الصيانة", at.get("resumed") or t["received_at"],
             t["status"] != IN_REPAIR or True),
            ("جاهز", t["ready_at"], bool(t["ready_at"])),
            ("التسليم", t["delivered_at"], bool(t["delivered_at"])),
        ]
        if t["status"] == FAILED or (t["status"] == DELIVERED and t["fail_reason"]):
            stages[2] = ("لم تتم", t["ready_at"], True)
        frame = QFrame()
        frame.setObjectName("card")
        row = QHBoxLayout(frame)
        for i, (name, when, done) in enumerate(stages):
            col = QVBoxLayout()
            circle = QLabel("✔" if done and i < 3 or done and name == "التسليم" else "●")
            circle.setAlignment(Qt.AlignCenter)
            circle.setFixedSize(52, 52)
            color = "#009688" if done else "#cbd5e1"
            if name == "لم تتم":
                color = "#dc2626"
                circle.setText("✖")
            circle.setStyleSheet(f"background:{color};color:white;border-radius:26px;"
                                 "font-size:22px;font-weight:bold")
            wrap = QHBoxLayout()
            wrap.addStretch(); wrap.addWidget(circle); wrap.addStretch()
            col.addLayout(wrap)
            lab = QLabel(name)
            lab.setAlignment(Qt.AlignCenter)
            lab.setStyleSheet("font-weight:bold;font-size:17px")
            col.addWidget(lab)
            when_lab = QLabel(core._fmt_dt(when) if when else "بانتظار")
            when_lab.setObjectName("muted")
            when_lab.setAlignment(Qt.AlignCenter)
            col.addWidget(when_lab)
            row.addLayout(col)
            if i < 3:
                line = QFrame()
                line.setFrameShape(QFrame.HLine)
                line.setStyleSheet(f"color:{'#009688' if stages[i+1][2] else '#cbd5e1'}")
                line.setFixedHeight(4)
                holder = QVBoxLayout()
                holder.addSpacing(24)
                holder.addWidget(line)
                holder.addStretch()
                row.addLayout(holder, 1)
        return frame

    # ------------------------------------------------------------ الإجراءات
    def _run(self, fn):
        try:
            fn()
        except ValueError as exc:
            err(self, exc)
            return False
        self.changed = True
        beep_success()
        self._build()
        return True

    def _complete(self):
        dlg = CompleteDialog(self)
        dlg.cost.setValue(self.ticket["estimated_cost"] or 0)
        if dlg.exec() == QDialog.Accepted:
            self._run(lambda: self.store.complete_repair(
                self.ticket_id, dlg.done.toPlainText(), dlg.cost.value()))

    def _fail(self):
        dlg = FailDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self._run(lambda: self.store.fail_repair(
                self.ticket_id, dlg.reason.currentText(), dlg.note.text()))

    def _suspend(self):
        dlg = SuspendDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self._run(lambda: self.store.suspend(
                self.ticket_id, dlg.reason.text(),
                dlg.followup.dateTime().toString("yyyy-MM-ddTHH:mm:ss")))

    def _resume(self):
        self._run(lambda: self.store.resume(self.ticket_id))

    def _deliver(self):
        dlg = DeliveryDialog(self.store, self.ticket, self)
        if dlg.exec() != QDialog.Accepted:
            return
        def do():
            done = self.store.deliver(self.ticket_id, dlg.receiver.text(),
                                      dlg.money_ok.isChecked(), dlg.acc_ok.isChecked())
            try:
                print_delivery_receipt(self, self.store, done)
            except Exception as exc:
                QMessageBox.warning(self, APP_NAME,
                                    f"تم التسليم لكن تعذّرت طباعة الوصل: {exc}")
        if self._run(do):
            QMessageBox.information(self, APP_NAME, "✔ تم التسليم وأُغلقت الفاتورة")

    def _undo(self):
        dlg = UndoDeliveryDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self._run(lambda: self.store.undo_delivery(
                self.ticket_id, dlg.password.text(), dlg.reason.text()))

    def _whatsapp(self):
        webbrowser.open(core.whatsapp_url(self.store, self.ticket))


# ---------------------------------------------------------------- الإعدادات
class SettingsDialog(QDialog):
    def __init__(self, store: Store, main_window, parent=None):
        super().__init__(parent)
        self.store = store
        self.main_window = main_window
        self.setWindowTitle("الإعدادات")
        self.resize(760, 640)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._company_tab(), "الشركة والطباعة")
        tabs.addTab(self._departments_tab(), "الأقسام والمسؤولون")
        tabs.addTab(self._backup_tab(), "الأمان والنسخ الاحتياطي")
        tabs.addTab(self._update_tab(), "المظهر والتحديث")
        lay.addWidget(tabs)
        save = QPushButton("حفظ الإعدادات")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        lay.addWidget(save)

    def _company_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.company = QLineEdit(self.store.get_setting("company_name"))
        self.company_phone = QLineEdit(self.store.get_setting("company_phone"))
        self.logo = QLineEdit(self.store.get_setting("logo_path"))
        logo_btn = QPushButton("اختيار شعار")
        logo_btn.clicked.connect(self._pick_logo)
        logo_row = QHBoxLayout()
        logo_row.addWidget(self.logo)
        logo_row.addWidget(logo_btn)
        self.printer_kind = QComboBox()
        self.printer_kind.addItem("ورق A4", "a4")
        self.printer_kind.addItem("طابعة حرارية 80mm", "thermal80")
        idx = self.printer_kind.findData(self.store.get_setting("printer_kind"))
        self.printer_kind.setCurrentIndex(max(idx, 0))
        self.terms = QPlainTextEdit(self.store.get_setting("terms"))
        form.addRow("اسم الشركة", self.company)
        form.addRow("هاتف الشركة", self.company_phone)
        form.addRow("الشعار", logo_row)
        form.addRow("نوع الطباعة", self.printer_kind)
        form.addRow("شروط الفاتورة", self.terms)
        return w

    def _pick_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, "اختر الشعار", "",
                                              "صور (*.png *.jpg *.jpeg)")
        if path:
            self.logo.setText(path)

    def _departments_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("الأقسام، كل قسم في سطر"))
        self.departments = QPlainTextEdit("\n".join(self.store.departments()))
        lay.addWidget(self.departments)
        lay.addWidget(QLabel("مسؤول كل قسم، بصيغة: القسم = اسم المسؤول"))
        mgrs = self.store.managers()
        self.managers = QPlainTextEdit(
            "\n".join(f"{k} = {v}" for k, v in mgrs.items()))
        lay.addWidget(self.managers)
        return w

    def _backup_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText(
            "معيّنة من قبل، اكتب جديدة للتغيير" if self.store.has_manager_password()
            else "عيّن كلمة مرور المدير للتراجع عن التسليم")
        form.addRow("كلمة مرور المدير", self.password)
        self.backup_dir2 = QLineEdit(self.store.get_setting("backup_dir2"))
        dir_btn = QPushButton("اختيار مجلد ثانٍ (فلاش أو سحابي)")
        dir_btn.clicked.connect(self._pick_dir2)
        row = QHBoxLayout()
        row.addWidget(self.backup_dir2)
        row.addWidget(dir_btn)
        form.addRow("مجلد نسخ ثانٍ", row)
        lay.addLayout(form)
        note = QLabel("نسخ تلقائي يومياً وعند الإغلاق، مع الاحتفاظ بآخر 30 نسخة. "
                      "البيانات محفوظة خارج مجلد البرنامج.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        now_btn = QPushButton("نسخ احتياطي الآن")
        now_btn.clicked.connect(self._backup_now)
        lay.addWidget(now_btn)
        lay.addWidget(QLabel("النسخ المحفوظة (الأحدث أولاً)"))
        self.backups = QListWidget()
        self._refresh_backups()
        lay.addWidget(self.backups)
        restore_btn = QPushButton("استرجاع النسخة المختارة")
        restore_btn.clicked.connect(self._restore)
        lay.addWidget(restore_btn)
        return w

    def _pick_dir2(self):
        path = QFileDialog.getExistingDirectory(self, "اختر مجلد النسخ الثاني")
        if path:
            self.backup_dir2.setText(path)

    def _refresh_backups(self):
        self.backups.clear()
        for p in core.list_backups(self.store):
            stamp = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %I:%M %p")
            self.backups.addItem(f"{stamp} — {p.name}")

    def _backup_now(self):
        self._save(silent=True)
        path = core.make_backup(self.store, reason="manual")
        self._refresh_backups()
        beep_success()
        QMessageBox.information(self, APP_NAME, f"✔ تم النسخ الاحتياطي:\n{path.name}")

    def _restore(self):
        item = self.backups.currentItem()
        if not item:
            QMessageBox.warning(self, APP_NAME, "اختر نسخة من القائمة أولاً")
            return
        name = item.text().split(" — ", 1)[1]
        path = self.store.dir / "backups" / name
        answer = QMessageBox.question(
            self, APP_NAME,
            "سيُحفظ نسخ من البيانات الحالية أولاً، ثم تُسترجع النسخة المختارة. متابعة؟")
        if answer != QMessageBox.Yes:
            return
        try:
            safety = core.restore_backup(self.store, path)
        except ValueError as exc:
            err(self, exc)
            return
        beep_success()
        QMessageBox.information(
            self, APP_NAME,
            f"✔ تم الاسترجاع. نسخة البيانات السابقة محفوظة باسم {safety.name}")
        self.main_window.refresh()
        self._refresh_backups()

    def _update_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.theme = QComboBox()
        self.theme.addItem("فاتح", "light")
        self.theme.addItem("داكن", "dark")
        idx = self.theme.findData(self.store.get_setting("theme"))
        self.theme.setCurrentIndex(max(idx, 0))
        form.addRow("المظهر", self.theme)
        form.addRow("الإصدار الحالي", QLabel(__version__))
        check = QPushButton("فحص التحديث الآن")
        check.clicked.connect(lambda: self.main_window.check_updates(manual=True))
        form.addRow("", check)
        note = QLabel("يُفحص GitHub Releases عند التشغيل ويُسأل قبل التحديث، "
                      "مع نسخة احتياطية وتحقق SHA-256. بلا أي Token.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        form.addRow("", note)
        return w

    def _save(self, silent=False):
        import json
        self.store.set_setting("company_name", self.company.text().strip()
                               or core.COMPANY_NAME)
        self.store.set_setting("company_phone", self.company_phone.text().strip())
        self.store.set_setting("logo_path", self.logo.text().strip())
        self.store.set_setting("printer_kind", self.printer_kind.currentData())
        self.store.set_setting("terms", self.terms.toPlainText())
        departments = [line.strip() for line in
                       self.departments.toPlainText().splitlines() if line.strip()]
        if departments:
            self.store.set_setting("departments", json.dumps(departments, ensure_ascii=False))
        managers = {}
        for line in self.managers.toPlainText().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() and v.strip():
                    managers[k.strip()] = v.strip()
        self.store.set_setting("managers", json.dumps(managers, ensure_ascii=False))
        self.store.set_setting("backup_dir2", self.backup_dir2.text().strip())
        self.store.set_setting("theme", self.theme.currentData())
        if self.password.text():
            self.store.set_manager_password(self.password.text())
            self.password.clear()
        QApplication.instance().setStyleSheet(style(self.theme.currentData()))
        self.main_window.refresh()
        if not silent:
            beep_success()
            self.accept()


# ---------------------------------------------------------------- التحديث
class UpdateWorker(QThread):
    found = Signal(object)
    failed = Signal(str)
    downloaded = Signal(str)
    progress = Signal(int, int)

    def __init__(self, repo, update=None):
        super().__init__()
        self.repo = repo
        self.update = update

    def run(self):
        try:
            if self.update is None:
                self.found.emit(core.check_update(self.repo))
            else:
                dest = core.data_dir() / "updates"
                path = core.download_and_verify(
                    self.update, dest,
                    progress=lambda d, t: self.progress.emit(d, t))
                self.downloaded.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))



class UpdateDialog(QDialog):
    """خانة تحميل الإصدار الجديد: ملاحظات الإصدار وشريط تقدم التنزيل."""
    start_download = Signal()

    def __init__(self, update, parent=None):
        super().__init__(parent)
        self.update = update
        self.setWindowTitle("تحديث ورشة المركز")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 16)
        lay.setSpacing(12)

        header = QWidget()
        header.setStyleSheet("background:#12355b")
        hl = QVBoxLayout(header)
        hl.setContentsMargins(22, 16, 22, 16)
        title = QLabel("⬇ يوجد إصدار جديد")
        title.setStyleSheet("color:white;font-size:24px;font-weight:bold")
        size_mb = (update.get("size") or 0) / 1048576
        sub = QLabel(f"الحالي {__version__}  ←  الجديد {update['version']}"
                     + (f"   •   حجم التحميل {size_mb:.1f} ميغابايت" if size_mb else ""))
        sub.setStyleSheet("color:#bfdbfe;font-size:15px")
        hl.addWidget(title)
        hl.addWidget(sub)
        lay.addWidget(header)

        notes_title = QLabel("ما الجديد في هذا الإصدار؟")
        notes_title.setStyleSheet("font-size:16px;font-weight:bold;margin:0 22px")
        lay.addWidget(notes_title)
        notes = QPlainTextEdit()
        notes.setReadOnly(True)
        clean = "\n".join(re.sub(r"^#+\s*", "", ln) for ln in
                          (update.get("notes") or "تحسينات وإصلاحات.").splitlines())
        notes.setPlainText(clean.strip())
        notes.setStyleSheet("margin:0 22px;font-size:14px")
        notes.setMinimumHeight(170)
        lay.addWidget(notes)

        safe = QLabel("✓ نسخة احتياطية قبل التحديث   ✓ تحقق SHA-256   ✓ بياناتك لا تُمس")
        safe.setStyleSheet("color:#16a34a;font-weight:bold;margin:0 22px")
        lay.addWidget(safe)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFormat("جاهز للتحميل")
        self.bar.setStyleSheet("margin:0 22px;height:26px;font-size:14px;font-weight:bold")
        lay.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setStyleSheet("margin:0 22px;color:#64748b")
        lay.addWidget(self.status)

        row = QHBoxLayout()
        row.setContentsMargins(22, 0, 22, 0)
        self.later_btn = QPushButton("لاحقاً")
        self.later_btn.setStyleSheet("padding:12px 22px;font-size:16px")
        self.later_btn.clicked.connect(self.reject)
        self.now_btn = QPushButton("⬇ تحديث الآن")
        self.now_btn.setStyleSheet(
            "background:#009688;color:white;border:none;border-radius:12px;"
            "padding:14px 30px;font-size:18px;font-weight:bold")
        self.now_btn.clicked.connect(self._begin)
        row.addWidget(self.later_btn)
        row.addStretch()
        row.addWidget(self.now_btn)
        lay.addLayout(row)

    def _begin(self):
        self.now_btn.setEnabled(False)
        self.later_btn.setEnabled(False)
        self.bar.setFormat("جارٍ التحميل… %p%")
        self.status.setText("جارٍ تحميل الإصدار الجديد من GitHub…")
        self.start_download.emit()

    def set_progress(self, done, total):
        if total:
            self.bar.setValue(min(100, int(done * 100 / total)))
            self.status.setText(
                f"تم تحميل {done/1048576:.1f} من {total/1048576:.1f} ميغابايت")
        else:
            self.bar.setRange(0, 0)

    def set_installing(self):
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.bar.setFormat("اكتمل التحميل والتحقق ✓")
        self.status.setText("جارٍ النسخ الاحتياطي ثم التثبيت، سيُغلق البرنامج ويفتح بالإصدار الجديد…")

    def set_failed(self, msg):
        self.bar.setFormat("تعذّر التحديث")
        self.status.setText(msg)
        self.now_btn.setEnabled(True)
        self.now_btn.setText("إعادة المحاولة")
        self.later_btn.setEnabled(True)


# ---------------------------------------------------------------- الشاشة الرئيسية
class MainWindow(QMainWindow):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.filter_status = None
        self.setWindowTitle(f"{APP_NAME} — {store.get_setting('company_name')}")
        self.resize(1420, 920)
        self._build()
        self.refresh()
        QTimer.singleShot(1200, lambda: self.check_updates(manual=False))

    def _build(self):
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 18)
        lay.setSpacing(14)

        header = QWidget()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(22, 14, 22, 14)
        title_box = QVBoxLayout()
        title = QLabel("⚒ ورشة المركز")
        title.setObjectName("title")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("subtitle")
        title_box.addWidget(title)
        title_box.addWidget(self.subtitle)
        hl.addLayout(title_box)
        hl.addStretch()
        self.date_label = QLabel(datetime.now().strftime("%Y-%m-%d"))
        self.date_label.setStyleSheet("color:#bfdbfe")
        hl.addWidget(self.date_label)
        settings_btn = QPushButton("⚙ الإعدادات")
        settings_btn.setObjectName("settings")
        settings_btn.clicked.connect(self._settings)
        hl.addWidget(settings_btn)
        lay.addWidget(header)

        body = QVBoxLayout()
        body.setContentsMargins(22, 0, 22, 0)
        body.setSpacing(14)

        top = QHBoxLayout()
        new_btn = QPushButton("+  استلام جديد")
        new_btn.setObjectName("primary")
        new_btn.setMinimumWidth(330)
        new_btn.clicked.connect(self._new_intake)
        top.addWidget(new_btn)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 امسح أو ابحث: باركود، رقم فاتورة، اسم أو هاتف")
        self.search.setStyleSheet("font-size:19px;padding:16px;border-radius:16px")
        self.search.textChanged.connect(lambda _: self.refresh())
        self.search.returnPressed.connect(self._search_enter)
        top.addWidget(self.search, 1)
        body.addLayout(top)

        cards = QHBoxLayout()
        self.card_buttons = {}
        for status in (IN_REPAIR, SUSPENDED, READY, FAILED, DELIVERED):
            btn = QPushButton()
            btn.setMinimumHeight(104)
            btn.clicked.connect(lambda _=False, s=status: self._toggle_filter(s))
            self.card_buttons[status] = btn
            cards.addWidget(btn)
        body.addLayout(cards)

        self.alert = QPushButton()
        self.alert.setObjectName("alert")
        self.alert.clicked.connect(self._show_overdue)
        body.addWidget(self.alert)

        list_title = QLabel("القطع الأقدم أولاً")
        list_title.setStyleSheet("font-size:22px;font-weight:bold")
        body.addWidget(list_title)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["رقم الفاتورة", "الزبون", "القطعة", "القسم والمسؤول",
             "موعد التسليم", "الحالة"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.doubleClicked.connect(self._open_row)
        body.addWidget(self.table, 1)

        self.summary = QLabel()
        self.summary.setStyleSheet("font-size:16px")
        body.addWidget(self.summary)
        lay.addLayout(body)
        self.setCentralWidget(central)

        self.toast = QLabel("✔ تم", self)
        self.toast.setObjectName("toast")
        self.toast.hide()
        QShortcut(QKeySequence("Ctrl+N"), self, self._new_intake)
        QShortcut(QKeySequence("Ctrl+F"), self, self.search.setFocus)

    # ------------------------------------------------------------ العرض
    def refresh(self):
        company = self.store.get_setting("company_name")
        self.subtitle.setText(f"{company}، إدارة صيانة القطع")
        self.setWindowTitle(f"{APP_NAME} — {company}")
        counts = self.store.counts()
        for status, btn in self.card_buttons.items():
            selected = self.filter_status == status
            btn.setText(f"{STATUS_AR[status]}\n{counts[status]} فاتورة")
            btn.setStyleSheet(
                f"text-align:right;font-size:18px;border-radius:16px;padding:14px;"
                f"border:2px solid {STATUS_COLOR[status] if selected else '#dbe3ee'};"
                f"border-right:10px solid {STATUS_COLOR[status]};"
                + ("background:#eff6ff;" if selected else ""))
        overdue = self.store.overdue()
        self.alert.setVisible(bool(overdue))
        if overdue:
            self.alert.setText(
                f"⚠ تنبيه: {len(overdue)} قطعة تجاوزت موعد التسليم — "
                "اضغط لعرضها، والأقدم أولاً")
        rows = self.store.search(self.search.text(), self.filter_status)
        self._rows = rows
        self.table.setRowCount(len(rows))
        overdue_ids = {t["id"] for t in overdue}
        for r, t in enumerate(rows):
            values = [t["invoice_no"], t["customer_name"], t["item"],
                      t["department"] + (f"، {t['manager']}" if t["manager"] else ""),
                      core._fmt_dt(t["expected_at"]), STATUS_AR[t["status"]]]
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if c == 0:
                    item.setFont(QFont("Segoe UI", 11, QFont.Bold))
                if c == 4 and t["id"] in overdue_ids:
                    item.setForeground(Qt.red)
                    item.setText("⚠ " + str(value))
                if c == 5:
                    item.setForeground(Qt.white)
                    from PySide6.QtGui import QColor
                    item.setBackground(QColor(STATUS_COLOR[t["status"]]))
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r, c, item)
            self.table.setRowHeight(r, 46)
        s = self.store.daily_summary()
        self.summary.setText(
            f"<b>ملخص اليوم:</b> المستلم {s['received']}، المنجز {s['done']}، "
            f"المسلّم {s['delivered']}، المتأخر {s['overdue']}، "
            f"المقبوض {money(s['collected'])}")
        self.search.setFocus()

    def show_toast(self, text):
        self.toast.setText("✔ " + text)
        self.toast.adjustSize()
        self.toast.move((self.width() - self.toast.width()) // 2, 130)
        self.toast.show()
        self.toast.raise_()
        QTimer.singleShot(2600, self.toast.hide)

    # ------------------------------------------------------------ الأفعال
    def _toggle_filter(self, status):
        self.filter_status = None if self.filter_status == status else status
        self.refresh()

    def _show_overdue(self):
        self.filter_status = None
        self.search.clear()
        self.refresh()
        if self._rows:
            overdue_ids = [t["id"] for t in self.store.overdue()]
            for r, t in enumerate(self._rows):
                if t["id"] in overdue_ids:
                    self.table.selectRow(r)
                    self.table.scrollToItem(self.table.item(r, 0))
                    break

    def _search_enter(self):
        text = self.search.text().strip()
        ticket = self.store.get_by_invoice(text)
        if ticket:
            beep_success()
            self._open_ticket(ticket["id"])
        elif len(self._rows) == 1:
            beep_success()
            self._open_ticket(self._rows[0]["id"])

    def _open_row(self, index):
        if 0 <= index.row() < len(self._rows):
            self._open_ticket(self._rows[index.row()]["id"])

    def _open_ticket(self, ticket_id):
        dlg = TicketDialog(self.store, ticket_id, self)
        dlg.exec()
        self.refresh()
        if dlg.changed:
            self.show_toast("حُفظ التغيير")

    def _new_intake(self):
        dlg = IntakeDialog(self.store, self)
        if dlg.exec() == QDialog.Accepted and dlg.ticket:
            self.filter_status = None
            self.search.clear()
            self.refresh()
            self.show_toast(f"استُلمت القطعة {dlg.ticket['invoice_no']}")

    def _settings(self):
        SettingsDialog(self.store, self, self).exec()
        self.refresh()

    # ------------------------------------------------------------ التحديث
    def check_updates(self, manual=False):
        self._update_manual = manual
        self._worker = UpdateWorker(self.store.get_setting("github_repo"))
        self._worker.found.connect(self._update_found)
        self._worker.failed.connect(
            lambda msg: QMessageBox.warning(self, APP_NAME, f"تعذّر فحص التحديث: {msg}")
            if manual else None)
        self._worker.start()

    def _update_found(self, update):
        if not update:
            if self._update_manual:
                QMessageBox.information(self, APP_NAME,
                                        f"أنت على أحدث إصدار ({__version__})")
            return
        self._pending_update = update
        dlg = UpdateDialog(update, self)
        self._update_dlg = dlg

        def begin():
            self._worker = UpdateWorker(
                self.store.get_setting("github_repo"), update)
            self._worker.progress.connect(dlg.set_progress)
            self._worker.downloaded.connect(self._update_downloaded)
            self._worker.failed.connect(dlg.set_failed)
            self._worker.start()

        dlg.start_download.connect(begin)
        dlg.exec()

    def _update_downloaded(self, path):
        dlg = getattr(self, "_update_dlg", None)
        if dlg is not None:
            dlg.set_installing()
        try:
            core.make_backup(self.store, reason="before-update")
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME,
                                f"تعذّر النسخ الاحتياطي قبل التحديث، أُلغي: {exc}")
            return
        if not sys.platform.startswith("win"):
            QMessageBox.information(self, APP_NAME,
                                    f"نُزّل المثبّت وتُحقق منه:\n{path}")
            return
        # المثبّت يستبدل البرنامج فقط؛ البيانات في APPDATA لا تُمس،
        # وإن فشل يبقى الإصدار القديم كما هو.
        subprocess.Popen([path, "/SILENT", "/RESTART"], close_fds=True)
        QApplication.quit()

    def closeEvent(self, event):
        try:
            core.make_backup(self.store, reason="on-close")
        except Exception:
            pass
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("AzharAlRabie")
    store = Store()
    app.setStyleSheet(style(store.get_setting("theme", "light")))
    try:
        core.daily_backup_if_needed(store)
    except Exception:
        pass
    window = MainWindow(store)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
