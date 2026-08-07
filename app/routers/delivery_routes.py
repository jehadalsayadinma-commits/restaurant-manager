"""الوحدة 5: التوصيل والمندوبين.

- شركات التوصيل (تطبيقات) بنسبة عمولتها.
- مندوبون بمرتباتهم ووسائلهم.
- طلبات توصيل: قيمة، عمولة، رسوم محصّلة، تكلفة المندوب، وقود → صافي الربح.
- تسويات يومية مع المندوبين: ما استلمه، ما سلّمه، مكافآت، خصومات → عجز/زيادة.
- تقرير وتصدير إكسل/PDF.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_export, pdf_export
from ..models import Courier, CourierSettlement, DeliveryCompany, DeliveryOrder, User
from .deps import require_permission

router = APIRouter()

view = require_permission("delivery.view")
edit = require_permission("delivery.edit")
delete = require_permission("delivery.delete")
reports_perm = require_permission("delivery.reports")
export = require_permission("delivery.export")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/delivery"):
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


def courier_map(db: Session) -> dict:
    return {c.id: c for c in db.query(Courier).all()}


def company_map(db: Session) -> dict:
    return {c.id: c for c in db.query(DeliveryCompany).all()}


# ============================================================
#  الصفحة الرئيسية للتوصيل
# ============================================================

@router.get("", response_class=HTMLResponse)
def delivery_index(request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    couriers = db.query(Courier).filter(Courier.is_active == True).count()  # noqa: E712
    companies = db.query(DeliveryCompany).filter(DeliveryCompany.is_active == True).count()  # noqa: E712
    today_orders = db.query(DeliveryOrder).filter(DeliveryOrder.order_date == date.today()).all()
    recent = db.query(DeliveryOrder).order_by(DeliveryOrder.order_date.desc(), DeliveryOrder.id.desc()).limit(8).all()

    c_map = courier_map(db)
    co_map = company_map(db)

    order_rows = []
    for o in recent:
        order_rows.append({
            "order": o,
            "courier": c_map.get(o.courier_id),
            "company": co_map.get(o.company_id),
            "net": o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission,
        })

    today_totals = {
        "count": len(today_orders),
        "fees": sum(o.delivery_fee_collected for o in today_orders),
        "costs": sum(o.courier_cost + o.fuel_cost + o.commission for o in today_orders),
        "net": sum(o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission for o in today_orders),
    }

    stats = {
        "couriers": couriers,
        "companies": companies,
        "today_orders": today_totals["count"],
        "today_net": today_totals["net"],
    }
    ctx = make_context(
        request, db, user,
        stats=stats, order_rows=order_rows,
        currency=currency_of(db),
    )
    return render(request, "delivery/index.html", ctx)


# ============================================================
#  طلبات التوصيل
# ============================================================

@router.get("/orders", response_class=HTMLResponse)
def delivery_orders(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    courier_id: int = 0,
    status: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    d_from = parse_date(from_date) or date.today() - timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    q = db.query(DeliveryOrder).filter(DeliveryOrder.order_date >= d_from, DeliveryOrder.order_date <= d_to)
    if courier_id:
        q = q.filter(DeliveryOrder.courier_id == courier_id)
    if status:
        q = q.filter(DeliveryOrder.status == status)
    orders = q.order_by(DeliveryOrder.order_date.desc(), DeliveryOrder.id.desc()).all()

    c_map = courier_map(db)
    co_map = company_map(db)
    rows = []
    for o in orders:
        rows.append({
            "order": o,
            "courier": c_map.get(o.courier_id),
            "company": co_map.get(o.company_id),
            "net": round(o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission, 2),
        })

    totals = {
        "count": len(orders),
        "items": sum(o.items_total for o in orders),
        "fees": sum(o.delivery_fee_collected for o in orders),
        "commission": sum(o.commission for o in orders),
        "courier_cost": sum(o.courier_cost for o in orders),
        "fuel": sum(o.fuel_cost for o in orders),
        "net": sum(o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission for o in orders),
    }

    statuses = db.query(DeliveryOrder.status).distinct().all()
    status_list = [s[0] for s in statuses if s[0]]
    couriers = db.query(Courier).filter(Courier.is_active == True).order_by(Courier.name).all()  # noqa: E712

    ctx = make_context(
        request, db, user,
        rows=rows, totals=totals, couriers=couriers, status_list=status_list,
        filters={"from": d_from.isoformat(), "to": d_to.isoformat(), "courier_id": courier_id, "status": status},
        currency=currency_of(db),
    )
    return render(request, "delivery/orders.html", ctx)


@router.get("/orders/new", response_class=HTMLResponse)
def delivery_order_new(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    couriers = db.query(Courier).filter(Courier.is_active == True).order_by(Courier.name).all()  # noqa: E712
    companies = db.query(DeliveryCompany).filter(DeliveryCompany.is_active == True).order_by(DeliveryCompany.name).all()  # noqa: E712
    ctx = make_context(request, db, user, order=None, couriers=couriers, companies=companies, today=date.today().isoformat())
    return render(request, "delivery/order_form.html", ctx)


@router.get("/orders/{order_id}/edit", response_class=HTMLResponse)
def delivery_order_edit(order_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    order = db.get(DeliveryOrder, order_id)
    if not order:
        return RedirectResponse("/delivery/orders", status_code=303)
    couriers = db.query(Courier).filter(Courier.is_active == True).order_by(Courier.name).all()  # noqa: E712
    companies = db.query(DeliveryCompany).filter(DeliveryCompany.is_active == True).order_by(DeliveryCompany.name).all()  # noqa: E712
    ctx = make_context(request, db, user, order=order, couriers=couriers, companies=companies, today=date.today().isoformat())
    return render(request, "delivery/order_form.html", ctx)


@router.post("/orders/save")
def delivery_order_save(
    request: Request,
    order_id: int = Form(0),
    order_number: str = Form(""),
    order_date: str = Form(...),
    courier_id: int = Form(0),
    company_id: int = Form(0),
    zone: str = Form(""),
    distance_km: str = Form("0"),
    items_total: str = Form("0"),
    commission: str = Form("0"),
    delivery_fee_collected: str = Form("0"),
    courier_cost: str = Form("0"),
    fuel_cost: str = Form("0"),
    status: str = Form("تم"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    order = db.get(DeliveryOrder, order_id) if order_id else None
    if not order:
        order = DeliveryOrder()
        db.add(order)
    order.order_number = order_number.strip()
    order.order_date = parse_date(order_date, date.today())
    order.courier_id = courier_id or None
    order.company_id = company_id or None
    order.zone = zone.strip()
    order.distance_km = as_float(distance_km)
    order.items_total = as_float(items_total)
    order.commission = as_float(commission)
    order.delivery_fee_collected = as_float(delivery_fee_collected)
    order.courier_cost = as_float(courier_cost)
    order.fuel_cost = as_float(fuel_cost)
    order.status = status.strip() or "تم"
    order.notes = notes.strip()
    db.commit()
    return RedirectResponse("/delivery/orders", status_code=303)


@router.post("/orders/{order_id}/delete")
def delivery_order_delete(order_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    order = db.get(DeliveryOrder, order_id)
    if order:
        db.delete(order)
        db.commit()
    return redirect_back(request, "/delivery/orders")


# ============================================================
#  المندوبون وشركات التوصيل
# ============================================================

@router.get("/couriers", response_class=HTMLResponse)
def couriers_manage(request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    couriers = db.query(Courier).order_by(Courier.name).all()
    companies = db.query(DeliveryCompany).order_by(DeliveryCompany.name).all()
    ctx = make_context(request, db, user, couriers=couriers, companies=companies, today=date.today().isoformat())
    return render(request, "delivery/couriers.html", ctx)


@router.post("/couriers/save")
def courier_save(
    request: Request,
    courier_id: int = Form(0),
    name: str = Form(...),
    phone: str = Form(""),
    vehicle: str = Form(""),
    base_salary: str = Form("0"),
    hire_date: str = Form(""),
    is_active: str = Form("1"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request, "/delivery/couriers")
    courier = db.get(Courier, courier_id) if courier_id else None
    if not courier:
        courier = Courier(name=name)
        db.add(courier)
    courier.name = name
    courier.phone = phone.strip()
    courier.vehicle = vehicle.strip()
    courier.base_salary = as_float(base_salary)
    courier.hire_date = parse_date(hire_date) if hire_date else None
    courier.is_active = (is_active == "1")
    courier.notes = notes.strip()
    db.commit()
    return redirect_back(request, "/delivery/couriers")


@router.post("/couriers/{courier_id}/delete")
def courier_delete(courier_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    courier = db.get(Courier, courier_id)
    if courier:
        db.delete(courier)
        db.commit()
    return redirect_back(request, "/delivery/couriers")


@router.post("/companies/save")
def company_save(
    request: Request,
    company_id: int = Form(0),
    name: str = Form(...),
    commission_pct: str = Form("0"),
    is_active: str = Form("1"),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request, "/delivery/couriers")
    company = db.get(DeliveryCompany, company_id) if company_id else None
    if not company:
        company = DeliveryCompany(name=name)
        db.add(company)
    company.name = name
    company.commission_pct = as_float(commission_pct)
    company.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request, "/delivery/couriers")


@router.post("/companies/{company_id}/delete")
def company_delete(company_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    company = db.get(DeliveryCompany, company_id)
    if company:
        db.delete(company)
        db.commit()
    return redirect_back(request, "/delivery/couriers")


# ============================================================
#  تسويات المندوبين
# ============================================================

def settlement_shortage(s: CourierSettlement) -> float:
    """العجز/الزيادة: ما كان يجب تسليمه - ما سلّمه.
    موجب = عجز على المندوب، سالب = زيادة.
    """
    expected = s.cash_received + s.bonuses - s.deductions
    return round(expected - s.cash_turned_in, 2)


@router.get("/settlements", response_class=HTMLResponse)
def settlements_manage(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    courier_id: int = 0,
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    d_from = parse_date(from_date) or date.today() - timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    q = db.query(CourierSettlement).filter(CourierSettlement.settle_date >= d_from, CourierSettlement.settle_date <= d_to)
    if courier_id:
        q = q.filter(CourierSettlement.courier_id == courier_id)
    settlements = q.order_by(CourierSettlement.settle_date.desc(), CourierSettlement.id.desc()).all()

    c_map = courier_map(db)
    rows = []
    for s in settlements:
        rows.append({"s": s, "courier": c_map.get(s.courier_id), "shortage": settlement_shortage(s)})

    totals = {
        "count": len(settlements),
        "received": sum(s.cash_received for s in settlements),
        "turned": sum(s.cash_turned_in for s in settlements),
        "bonuses": sum(s.bonuses for s in settlements),
        "deductions": sum(s.deductions for s in settlements),
        "shortage": sum(settlement_shortage(s) for s in settlements),
    }

    couriers = db.query(Courier).filter(Courier.is_active == True).order_by(Courier.name).all()  # noqa: E712
    ctx = make_context(
        request, db, user,
        rows=rows, totals=totals, couriers=couriers,
        filters={"from": d_from.isoformat(), "to": d_to.isoformat(), "courier_id": courier_id},
        today=date.today().isoformat(),
        currency=currency_of(db),
    )
    return render(request, "delivery/settlements.html", ctx)


@router.post("/settlements/save")
def settlement_save(
    request: Request,
    settlement_id: int = Form(0),
    courier_id: int = Form(...),
    settle_date: str = Form(...),
    trips: str = Form("0"),
    cash_received: str = Form("0"),
    cash_turned_in: str = Form("0"),
    bonuses: str = Form("0"),
    deductions: str = Form("0"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    s = db.get(CourierSettlement, settlement_id) if settlement_id else None
    if not s:
        s = CourierSettlement()
        db.add(s)
    s.courier_id = courier_id
    s.settle_date = parse_date(settle_date, date.today())
    s.trips = int(as_float(trips))
    s.cash_received = as_float(cash_received)
    s.cash_turned_in = as_float(cash_turned_in)
    s.bonuses = as_float(bonuses)
    s.deductions = as_float(deductions)
    s.shortage_excess = settlement_shortage(s)
    s.notes = notes.strip()
    db.commit()
    return redirect_back(request, "/delivery/settlements")


@router.post("/settlements/{settlement_id}/delete")
def settlement_delete(settlement_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    s = db.get(CourierSettlement, settlement_id)
    if s:
        db.delete(s)
        db.commit()
    return redirect_back(request, "/delivery/settlements")


# ============================================================
#  تقرير التوصيل
# ============================================================

@router.get("/report", response_class=HTMLResponse)
def delivery_report(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(reports_perm),
):
    d_from = parse_date(from_date) or date.today() - timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    orders = db.query(DeliveryOrder).filter(DeliveryOrder.order_date >= d_from, DeliveryOrder.order_date <= d_to).order_by(DeliveryOrder.order_date).all()

    # إجمالي الشركات
    co_map = company_map(db)
    company_totals = {}
    for o in orders:
        name = co_map.get(o.company_id).name if o.company_id and co_map.get(o.company_id) else "بدون شركة"
        t = company_totals.setdefault(name, {"count": 0, "fees": 0, "commission": 0, "costs": 0, "net": 0})
        t["count"] += 1
        t["fees"] += o.delivery_fee_collected
        t["commission"] += o.commission
        t["costs"] += o.courier_cost + o.fuel_cost
        t["net"] += o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission

    company_rows = [{"name": k, **v} for k, v in sorted(company_totals.items())]

    # إجمالي المندوبين
    c_map = courier_map(db)
    courier_totals = {}
    for o in orders:
        name = c_map.get(o.courier_id).name if o.courier_id and c_map.get(o.courier_id) else "بدون مندوب"
        t = courier_totals.setdefault(name, {"count": 0, "fees": 0, "costs": 0, "net": 0})
        t["count"] += 1
        t["fees"] += o.delivery_fee_collected
        t["costs"] += o.courier_cost + o.fuel_cost
        t["net"] += o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission

    courier_rows = [{"name": k, **v} for k, v in sorted(courier_totals.items())]

    # الحالة (تم/مرتجع/ملغي)
    status_counts = {}
    for o in orders:
        status_counts[o.status] = status_counts.get(o.status, 0) + 1

    totals = {
        "count": len(orders),
        "fees": sum(o.delivery_fee_collected for o in orders),
        "commission": sum(o.commission for o in orders),
        "courier_cost": sum(o.courier_cost for o in orders),
        "fuel": sum(o.fuel_cost for o in orders),
        "net": sum(o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission for o in orders),
    }

    labels = [r["name"] for r in courier_rows]
    chart_data = {"fees": [r["fees"] for r in courier_rows], "net": [r["net"] for r in courier_rows]}

    ctx = make_context(
        request, db, user,
        totals=totals, company_rows=company_rows, courier_rows=courier_rows, status_counts=status_counts,
        labels=labels, chart_data=chart_data,
        filters={"from": d_from.isoformat(), "to": d_to.isoformat()},
        currency=currency_of(db),
    )
    return render(request, "delivery/report.html", ctx)


# ============================================================
#  التصدير
# ============================================================

@router.get("/orders/export")
def delivery_export(
    request: Request,
    fmt: str = "xlsx",
    from_date: str = "",
    to_date: str = "",
    courier_id: int = 0,
    status: str = "",
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    d_from = parse_date(from_date) or date.today() - timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    q = db.query(DeliveryOrder).filter(DeliveryOrder.order_date >= d_from, DeliveryOrder.order_date <= d_to)
    if courier_id:
        q = q.filter(DeliveryOrder.courier_id == courier_id)
    if status:
        q = q.filter(DeliveryOrder.status == status)
    orders = q.order_by(DeliveryOrder.order_date).all()

    c_map = courier_map(db)
    co_map = company_map(db)

    columns = [
        ("t", "التاريخ"), ("t", "رقم الطلب"), ("t", "المندوب"), ("t", "الشركة"),
        ("t", "المنطقة"), ("r", "المسافة"), ("r", "قيمة الطلب"),
        ("r", "العمولة"), ("r", "رسوم محصّلة"), ("r", "تكلفة المندوب"),
        ("r", "الوقود"), ("r", "الصافي"), ("t", "الحالة"),
    ]
    rows = []
    for o in orders:
        courier = c_map.get(o.courier_id)
        company = co_map.get(o.company_id)
        net = o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission
        rows.append([
            o.order_date.isoformat(), o.order_number,
            courier.name if courier else "—", company.name if company else "—",
            o.zone, o.distance_km, o.items_total, o.commission,
            o.delivery_fee_collected, o.courier_cost, o.fuel_cost, round(net, 2), o.status,
        ])

    title = "تقرير طلبات التوصيل"
    name = f"delivery_{d_from}_{d_to}.{fmt}"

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
