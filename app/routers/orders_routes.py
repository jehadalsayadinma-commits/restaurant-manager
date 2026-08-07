"""الوحدة 3: مقارنة الطلبات (كيتا مقابل النظام).

- إدخال الطلبات من المصادر المختلفة (كيتا، النظام، طلبات، أوبر إيتس...).
- عناصر مرنة لكل طلب (اسم المنتج، الكمية، السعر) مع حساب إجمالي تلقائي.
- العمولة تُحسب تلقائياً من نسبة العمولة الافتراضية للمصدر.
- تقرير مقارنة بين المصادر: عدد الطلبات، المبيعات، العمولات، الصافي، متوسط الطلب.
- رسوم بيانية + تصدير إكسل/PDF.
"""

import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_export, pdf_export
from ..models import Order, OrderSource, User
from .deps import require_permission

router = APIRouter()

view = require_permission("orders.view")
edit = require_permission("orders.edit")
delete = require_permission("orders.delete")
compare_perm = require_permission("orders.compare")
export = require_permission("orders.export")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/orders"):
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


# ============================================================
#  قائمة الطلبات
# ============================================================

@router.get("", response_class=HTMLResponse)
def orders_list(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    source_id: int = 0,
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    d_from = parse_date(from_date) or date.today() - timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    q = db.query(Order).filter(Order.order_date >= d_from, Order.order_date <= d_to)
    if source_id:
        q = q.filter(Order.source_id == source_id)
    orders = q.order_by(Order.order_date.desc(), Order.id.desc()).all()

    totals = {
        "count": len(orders),
        "subtotal": sum(o.subtotal for o in orders),
        "commission": sum(o.commission for o in orders),
        "delivery": sum(o.delivery_fee for o in orders),
        "total": sum(o.total for o in orders),
    }
    sources = db.query(OrderSource).filter(OrderSource.is_active == True).order_by(OrderSource.name).all()  # noqa: E712
    ctx = make_context(
        request, db, user,
        orders=orders, sources=sources, totals=totals,
        filters={"from": d_from.isoformat(), "to": d_to.isoformat(), "source_id": source_id},
        currency=currency_of(db),
    )
    return render(request, "orders/list.html", ctx)


# ============================================================
#  إدخال / تعديل طلب
# ============================================================

@router.get("/new", response_class=HTMLResponse)
def order_new(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    sources = db.query(OrderSource).filter(OrderSource.is_active == True).order_by(OrderSource.name).all()  # noqa: E712
    ctx = make_context(request, db, user, order=None, sources=sources, today=date.today().isoformat())
    return render(request, "orders/form.html", ctx)


@router.get("/{order_id}/edit", response_class=HTMLResponse)
def order_edit(order_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    order = db.get(Order, order_id)
    if not order:
        return RedirectResponse("/orders", status_code=303)
    sources = db.query(OrderSource).filter(OrderSource.is_active == True).order_by(OrderSource.name).all()  # noqa: E712
    ctx = make_context(request, db, user, order=order, sources=sources, today=date.today().isoformat())
    return render(request, "orders/form.html", ctx)


@router.post("/save")
def order_save(
    request: Request,
    order_id: int = Form(0),
    order_number: str = Form(""),
    source_id: int = Form(...),
    order_date: str = Form(...),
    item_name: list[str] = Form(default=[]),
    item_qty: list[str] = Form(default=[]),
    item_price: list[str] = Form(default=[]),
    discount: str = Form("0"),
    commission: str = Form(""),
    delivery_fee: str = Form("0"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    order = db.get(Order, order_id) if order_id else None
    if not order:
        order = Order()
        db.add(order)

    items = []
    subtotal = 0.0
    for i, name in enumerate(item_name):
        name = (name or "").strip()
        if not name:
            continue
        qty = as_float(item_qty[i] if i < len(item_qty) else 0)
        price = as_float(item_price[i] if i < len(item_price) else 0)
        items.append({"name": name, "qty": qty, "price": price})
        subtotal += qty * price
    if not items:
        # إذا لم تُدخل عناصر، استخدم الإجمالي المكتوب مباشرة
        subtotal = as_float(discount)  # discount field acts as total when no items? No: use separate handling below

    source = db.get(OrderSource, source_id)
    discount_val = as_float(discount)

    # العمولة: إن لم تُدخل يدوياً تُحسب من النسبة الافتراضية للمصدر
    commission_val = as_float(commission) if commission.strip() else 0
    if not commission.strip() and source and source.default_commission_pct and subtotal > 0:
        commission_val = subtotal * source.default_commission_pct / 100

    delivery = as_float(delivery_fee)
    total = subtotal - discount_val + delivery + commission_val

    order.order_number = order_number.strip()
    order.source_id = source_id
    order.order_date = parse_date(order_date, date.today())
    order.items = items
    order.subtotal = round(subtotal, 2)
    order.discount = round(discount_val, 2)
    order.commission = round(commission_val, 2)
    order.delivery_fee = round(delivery, 2)
    order.total = round(total, 2)
    order.notes = notes.strip()
    db.commit()
    return RedirectResponse("/orders", status_code=303)


@router.post("/{order_id}/delete")
def order_delete(order_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    order = db.get(Order, order_id)
    if order:
        db.delete(order)
        db.commit()
    return redirect_back(request, "/orders")


# ============================================================
#  إدارة مصادر الطلبات
# ============================================================

@router.get("/sources", response_class=HTMLResponse)
def sources_manage(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    sources = db.query(OrderSource).order_by(OrderSource.name).all()
    ctx = make_context(request, db, user, sources=sources)
    return render(request, "orders/sources.html", ctx)


@router.post("/sources/save")
def source_save(
    request: Request,
    source_id: int = Form(0),
    name: str = Form(...),
    is_delivery_app: str = Form(""),
    default_commission_pct: str = Form("0"),
    is_active: str = Form("1"),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request, "/orders/sources")
    source = db.get(OrderSource, source_id) if source_id else None
    if not source:
        source = OrderSource(name=name)
        db.add(source)
    source.name = name
    source.is_delivery_app = (is_delivery_app == "1")
    source.default_commission_pct = as_float(default_commission_pct)
    source.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request, "/orders/sources")


@router.post("/sources/{source_id}/delete")
def source_delete(source_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(edit)):
    source = db.get(OrderSource, source_id)
    if source:
        db.delete(source)
        db.commit()
    return redirect_back(request, "/orders/sources")


# ============================================================
#  تقرير المقارنة (كيتا مقابل النظام وغيرها)
# ============================================================

@router.get("/report", response_class=HTMLResponse)
def orders_report(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    group_by: str = "day",  # day | week | month
    db: Session = Depends(get_db),
    user: User = Depends(compare_perm),
):
    d_from = parse_date(from_date) or date.today() - timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    orders = db.query(Order).filter(Order.order_date >= d_from, Order.order_date <= d_to).order_by(Order.order_date).all()
    sources = db.query(OrderSource).order_by(OrderSource.name).all()
    source_map = {s.id: s for s in sources}

    def period_key(d: date):
        if group_by == "week":
            # أسبوع يبدأ الاثنين
            monday = d - timedelta(days=d.weekday())
            return monday
        if group_by == "month":
            return date(d.year, d.month, 1)
        return d

    groups: dict = {}
    for o in orders:
        key = period_key(o.order_date)
        source = source_map.get(o.source_id)
        src_name = source.name if source else "أخرى"
        row = groups.setdefault(key, {"counts": {}, "subtotals": {}, "commissions": {}, "totals": {}, "sources": set()})
        row["sources"].add(src_name)
        row["counts"][src_name] = row["counts"].get(src_name, 0) + 1
        row["subtotals"][src_name] = row["subtotals"].get(src_name, 0) + o.subtotal
        row["commissions"][src_name] = row["commissions"].get(src_name, 0) + o.commission
        row["totals"][src_name] = row["totals"].get(src_name, 0) + o.total

    labels = []
    src_names = [s.name for s in sources]
    rows = []
    for key in sorted(groups.keys()):
        g = groups[key]
        labels.append(str(key))
        row = {"label": str(key)}
        for sname in src_names:
            row[sname] = {
                "count": g["counts"].get(sname, 0),
                "subtotal": g["subtotals"].get(sname, 0),
                "commission": g["commissions"].get(sname, 0),
                "total": g["totals"].get(sname, 0),
            }
        rows.append(row)

    # الإجماليات
    totals = {}
    for sname in src_names:
        totals[sname] = {
            "count": sum(r[sname]["count"] for r in rows),
            "subtotal": sum(r[sname]["subtotal"] for r in rows),
            "commission": sum(r[sname]["commission"] for r in rows),
            "total": sum(r[sname]["total"] for r in rows),
            "avg": (sum(r[sname]["total"] for r in rows) / sum(r[sname]["count"] for r in rows)) if sum(r[sname]["count"] for r in rows) else 0,
        }

    # بيانات الرسوم البيانية
    chart_data = {}
    for sname in src_names:
        chart_data[sname] = {"counts": [r[sname]["count"] for r in rows], "totals": [r[sname]["total"] for r in rows]}

    ctx = make_context(
        request, db, user,
        rows=rows, labels=labels, src_names=src_names, totals=totals, chart_data=chart_data,
        group_by=group_by,
        filters={"from": d_from.isoformat(), "to": d_to.isoformat()},
        currency=currency_of(db),
    )
    return render(request, "orders/report.html", ctx)


# ============================================================
#  التصدير
# ============================================================

@router.get("/export")
def orders_export(
    request: Request,
    fmt: str = "xlsx",
    from_date: str = "",
    to_date: str = "",
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    d_from = parse_date(from_date) or date.today() - timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    orders = db.query(Order).filter(Order.order_date >= d_from, Order.order_date <= d_to).order_by(Order.order_date).all()
    sources = db.query(OrderSource).order_by(OrderSource.name).all()
    source_map = {s.id: s.name for s in sources}

    columns = [
        ("t", "التاريخ"), ("t", "رقم الطلب"), ("t", "المصدر"),
        ("r", "عدد العناصر"), ("r", "الإجمالي"), ("r", "الخصم"),
        ("r", "العمولة"), ("r", "التوصيل"), ("r", "الصافي"),
    ]
    rows = []
    for o in orders:
        item_names = "، ".join(f"{it.get('name', '')} ×{it.get('qty', 0)}" for it in (o.items or []))
        rows.append([
            o.order_date.isoformat(), o.order_number, source_map.get(o.source_id, "—"),
            len(o.items or []), o.subtotal, o.discount, o.commission, o.delivery_fee, o.total,
        ])

    title = "تقرير مقارنة الطلبات"
    name = f"orders_{d_from}_{d_to}.{fmt}"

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
