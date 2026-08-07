"""الوحدة 6: المرتجعات — تسجيل وتقارير.

- تسجيل مرتجع: كاشير + قيمة + أصناف + سبب + تاريخ + مرفق.
- تقارير يومي/أسبوعي/شهري مع:
    - كشف الكاشيرات (القيمة والعدد والنسبة).
    - حالات بدون مرفق وحالات بدون سبب موضح.
    - مقارنة الفترة الحالية بالفترة السابقة (أسبوع/شهر).
    - رسم دونات لتوزيع قيمة مرتجع كل كاشير.
- تصدير إكسل/PDF.
"""

import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_export, pdf_export
from ..models import Cashier, ReturnEntry, User
from .deps import require_permission

router = APIRouter()

view = require_permission("returns.view")
edit = require_permission("returns.edit")
delete = require_permission("returns.delete")
reports_perm = require_permission("returns.reports")
export = require_permission("returns.export")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/returns"):
    return RedirectResponse(request.headers.get("referer", default), status_code=303)


def parse_date(value: str, default=None):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def as_float(value) -> float:
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0


def currency_of(db: Session) -> str:
    return get_settings(db).get("currency", "ج.م")


def parse_items(raw_items: list[str], raw_qty: list[str], raw_price: list[str]) -> list[dict]:
    """تحويل قوائم النموذج إلى قائمة أصناف JSON."""
    items = []
    for i, name in enumerate(raw_items):
        name = (name or "").strip()
        if not name:
            continue
        qty = as_float(raw_qty[i] if i < len(raw_qty) else 0)
        price = as_float(raw_price[i] if i < len(raw_price) else 0)
        items.append({"name": name, "qty": qty, "price": price})
    return items


RANGE_PRESETS = {
    "day": ("اليوم", 1),
    "week": ("آخر 7 أيام", 7),
    "month": ("آخر 30 يوم", 30),
    "all": ("كل الفترات", None),
}


def resolve_range(request: Request) -> tuple[date | None, date, date, str, str, date | None, date]:
    """يعيد (منذ، نهاية، التسمية، المفتاح) مع فترة المقارنة السابقة."""
    key = request.query_params.get("range", "week")
    label, days = RANGE_PRESETS.get(key, RANGE_PRESETS["week"])
    today = date.today()
    since = today - timedelta(days=days - 1) if days else None
    if since is None:
        # الكل: المقارنة مع نفس عدد أيام أطول فترة مسجلة
        first = _earliest_date(request)
        return None, today, label, key, None, None
    prev_end = since - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    return since, today, label, key, prev_start, prev_end


def _earliest_date(request: Request) -> date | None:
    """أقدم تاريخ مرتجع في قاعدة البيانات (يُستخدم كبداية مقارنة)."""
    try:
        from ..database import SessionLocal
        db = SessionLocal()
        try:
            row = db.query(ReturnEntry).order_by(ReturnEntry.return_date).first()
            return row.return_date if row else None
        finally:
            db.close()
    except Exception:
        return None


def _aggregate(db: Session, start: date | None, end: date) -> dict:
    q = db.query(ReturnEntry)
    if start:
        q = q.filter(ReturnEntry.return_date >= start, ReturnEntry.return_date <= end)
    rows = q.all()
    total = sum(r.value for r in rows)
    return {
        "count": len(rows),
        "total": total,
        "no_attachment": sum(1 for r in rows if not r.attachment_provided),
        "no_reason": sum(1 for r in rows if not r.reason_clarified),
        "no_attachment_value": sum(r.value for r in rows if not r.attachment_provided),
        "no_reason_value": sum(r.value for r in rows if not r.reason_clarified),
        "rows": rows,
    }


# ============================================================
#  القائمة
# ============================================================

@router.get("", response_class=HTMLResponse)
def returns_list(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    cashier_id: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    q = db.query(ReturnEntry)
    d_from = parse_date(from_date)
    d_to = parse_date(to_date)
    if d_from:
        q = q.filter(ReturnEntry.return_date >= d_from)
    if d_to:
        q = q.filter(ReturnEntry.return_date <= d_to)
    cid = cashier_id.strip()
    if cid.isdigit():
        q = q.filter(ReturnEntry.cashier_id == int(cid))
    entries = q.order_by(ReturnEntry.return_date.desc(), ReturnEntry.id.desc()).all()

    total = sum(e.value for e in entries)
    cashiers = db.query(Cashier).order_by(Cashier.name).all()
    ctx = make_context(
        request, db, user,
        entries=entries, total=total, cashiers=cashiers,
        currency=currency_of(db),
        filter_from=from_date, filter_to=to_date, filter_cashier=cashier_id,
        today=date.today().isoformat(),
    )
    return render(request, "returns/list.html", ctx)


# ============================================================
#  نموذج إضافة / تعديل
# ============================================================

@router.get("/new", response_class=HTMLResponse)
def return_new(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    cashiers = db.query(Cashier).order_by(Cashier.name).all()
    ctx = make_context(
        request, db, user,
        entry=None, cashiers=cashiers, today=date.today().isoformat(),
    )
    return render(request, "returns/form.html", ctx)


@router.get("/{entry_id}/edit", response_class=HTMLResponse)
def return_edit(entry_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    entry = db.get(ReturnEntry, entry_id)
    if not entry:
        return RedirectResponse("/returns", status_code=303)
    cashiers = db.query(Cashier).order_by(Cashier.name).all()
    ctx = make_context(
        request, db, user,
        entry=entry, cashiers=cashiers, today=date.today().isoformat(),
    )
    return render(request, "returns/form.html", ctx)


@router.post("/save")
def return_save(
    request: Request,
    entry_id: int = Form(0),
    return_date: str = Form(...),
    cashier_id: str = Form(""),
    cashier_name: str = Form(""),
    value: str = Form("0"),
    reason: str = Form(""),
    reason_clarified: str = Form(""),
    attachment_provided: str = Form(""),
    item_name: list[str] = Form(default=[]),
    item_qty: list[str] = Form(default=[]),
    item_price: list[str] = Form(default=[]),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    entry = db.get(ReturnEntry, entry_id) if entry_id else None
    if not entry:
        entry = ReturnEntry()
        entry.created_by = None
        db.add(entry)

    cid = cashier_id.strip()
    entry.return_date = parse_date(return_date, date.today())
    entry.cashier_id = int(cid) if cid.isdigit() else None
    entry.cashier_name = (cashier_name or "").strip()
    entry.value = as_float(value)
    entry.reason = (reason or "").strip()
    entry.reason_clarified = (reason_clarified == "1")
    entry.attachment_provided = (attachment_provided == "1")
    entry.items = parse_items(item_name, item_qty, item_price)
    entry.notes = (notes or "").strip()
    db.commit()
    return RedirectResponse(f"/returns?from_date={entry.return_date.isoformat()}", status_code=303)


@router.post("/{entry_id}/delete")
def return_delete(entry_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    entry = db.get(ReturnEntry, entry_id)
    if entry:
        db.delete(entry)
        db.commit()
    return redirect_back(request, "/returns")


# ============================================================
#  التقرير (يومي/أسبوعي/شهري + مقارنة + دونات)
# ============================================================

@router.get("/report", response_class=HTMLResponse)
def returns_report(request: Request, db: Session = Depends(get_db), user: User = Depends(reports_perm)):
    since, today, range_label, range_key, prev_start, prev_end = resolve_range(request)
    cur = _aggregate(db, since, today)

    # كشف الكاشيرات
    by_cashier: dict = {}
    for r in cur["rows"]:
        name = r.name_display or "غير محدد"
        rec = by_cashier.setdefault(name, {"count": 0, "total": 0.0})
        rec["count"] += 1
        rec["total"] += r.value
    cashier_rows = sorted(by_cashier.items(), key=lambda x: -x[1]["total"])
    cashier_rows = [
        {"name": name, **rec,
         "pct": (rec["total"] / cur["total"] * 100) if cur["total"] else 0}
        for name, rec in cashier_rows
    ]

    # المقارنة مع الفترة السابقة
    prev = _aggregate(db, prev_start, prev_end) if prev_start else {"count": 0, "total": 0.0}
    if prev["total"]:
        delta = cur["total"] - prev["total"]
        delta_pct = round(delta / prev["total"] * 100, 1)
    else:
        delta = cur["total"]
        delta_pct = None

    # بيانات رسم الدونات
    donut_labels = [r["name"] for r in cashier_rows]
    donut_vals = [round(r["total"], 2) for r in cashier_rows]

    # الاتجاه اليومي (شريط/خط)
    daily_map: dict = {}
    for r in cur["rows"]:
        daily_map[r.return_date] = daily_map.get(r.return_date, 0.0) + r.value
    daily_labels = sorted(str(d) for d in daily_map)
    daily_vals = [round(daily_map[date.fromisoformat(d)], 2) for d in daily_labels]

    ctx = make_context(
        request, db, user,
        cur=cur, prev=prev, delta=delta, delta_pct=delta_pct,
        range_label=range_label, range_key=range_key,
        range_presets=list(RANGE_PRESETS.keys()),
        from_label=str(since) if since else "بداية السجلات",
        to_label=str(today),
        cashier_rows=cashier_rows,
        donut_labels=donut_labels, donut_vals=donut_vals,
        daily_labels=daily_labels, daily_vals=daily_vals,
        currency=currency_of(db),
        today_iso=date.today().isoformat(),
    )
    return render(request, "returns/report.html", ctx)


# ============================================================
#  التصدير
# ============================================================

@router.get("/export")
def returns_export(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    fmt: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    q = db.query(ReturnEntry)
    d_from = parse_date(from_date)
    d_to = parse_date(to_date)
    if d_from:
        q = q.filter(ReturnEntry.return_date >= d_from)
    if d_to:
        q = q.filter(ReturnEntry.return_date <= d_to)
    entries = q.order_by(ReturnEntry.return_date, ReturnEntry.id).all()

    columns = [
        ("t", "التاريخ"), ("t", "الكاشير"), ("r", "القيمة"),
        ("t", "السبب"), ("t", "السبب موضح؟"), ("t", "المرتجع مرفق؟"), ("t", "الأصناف"),
    ]
    rows = []
    for e in entries:
        items_text = "، ".join(
            f"{it.get('name', '')} ×{it.get('qty', 0)}" for it in (e.items or [])
        )
        rows.append([
            e.return_date.isoformat(), e.name_display or "", e.value,
            e.reason, "نعم" if e.reason_clarified else "لا",
            "نعم" if e.attachment_provided else "لا", items_text,
        ])

    title = "تقرير المرتجعات"
    name = f"returns_{date.today():%Y%m%d}.{fmt}"

    if fmt == "pdf":
        buf, filename = pdf_export(title, columns, rows, name)
        media = "application/pdf"
    else:
        buf, filename = excel_export(title, columns, rows, name)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    return Response(
        content=buf.getvalue(),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
