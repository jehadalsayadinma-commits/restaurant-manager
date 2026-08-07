"""الوحدة 1: بيانات الكاشير اليومية — إدخال وتقارير وتصدير."""

from datetime import date, datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_export, pdf_export
from ..models import Cashier, CashierDay, User
from .deps import require_permission

router = APIRouter()

view = require_permission("cashier.view")
edit = require_permission("cashier.edit")
delete = require_permission("cashier.delete")
export = require_permission("cashier.export")
reports = require_permission("cashier.reports")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/cashier"):
    return RedirectResponse(request.headers.get("referer", default), status_code=303)


def parse_date(value: str, default=None) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def as_float(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0


# ============================================================
#  الصفحة الرئيسية (القائمة + الفلاتر + الإجماليات)
# ============================================================

@router.get("", response_class=HTMLResponse)
def cashier_list(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    cashier_id: int = 0,
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    d_from = parse_date(from_date) or date.today() - __import__("datetime").timedelta(days=30)
    d_to = parse_date(to_date) or date.today()

    q = db.query(CashierDay).filter(CashierDay.day >= d_from, CashierDay.day <= d_to)
    if cashier_id:
        q = q.filter(CashierDay.cashier_id == cashier_id)
    days = q.order_by(CashierDay.day.desc(), CashierDay.id.desc()).all()

    totals = {
        "entries": len(days),
        "cash": sum(d.cash for d in days),
        "network": sum(d.network for d in days),
        "keta": sum(d.keta for d in days),
        "system": sum(d.system_sales for d in days),
        "returns": sum(d.returns for d in days),
        "shortage": sum(d.shortage_excess for d in days),
    }

    cashiers = db.query(Cashier).filter(Cashier.is_active == True).order_by(Cashier.name).all()  # noqa: E712
    ctx = make_context(
        request, db, user,
        days=days, cashiers=cashiers, totals=totals,
        filters={"from": d_from.isoformat(), "to": d_to.isoformat(), "cashier_id": cashier_id},
        currency=get_settings(db).get("currency", "ج.م"),
    )
    return render(request, "cashier/list.html", ctx)


# ============================================================
#  إدخال / تعديل
# ============================================================

@router.get("/new", response_class=HTMLResponse)
def cashier_new(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    cashiers = db.query(Cashier).filter(Cashier.is_active == True).order_by(Cashier.name).all()  # noqa: E712
    ctx = make_context(request, db, user, cashiers=cashiers, day=None,
                       today=date.today().isoformat(), currency=get_settings(db).get("currency", "ج.م"))
    return render(request, "cashier/form.html", ctx)


@router.get("/{day_id}/edit", response_class=HTMLResponse)
def cashier_edit(day_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    day = db.get(CashierDay, day_id)
    if not day:
        return RedirectResponse("/cashier", status_code=303)
    cashiers = db.query(Cashier).filter(Cashier.is_active == True).order_by(Cashier.name).all()  # noqa: E712
    ctx = make_context(request, db, user, cashiers=cashiers, day=day,
                       today=date.today().isoformat(), currency=get_settings(db).get("currency", "ج.م"))
    return render(request, "cashier/form.html", ctx)


@router.post("/save")
def cashier_save(
    request: Request,
    day_id: int = Form(0),
    day: str = Form(...),
    cashier_id: int = Form(0),
    cashier_name: str = Form(""),
    cash: str = Form("0"),
    network: str = Form("0"),
    keta: str = Form("0"),
    system_sales: str = Form("0"),
    returns: str = Form("0"),
    shortage_excess: str = Form("0"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(edit),
):
    d = parse_date(day, date.today())
    record = db.get(CashierDay, day_id) if day_id else None
    if not record:
        record = CashierDay()
        record.created_by = user.id
        db.add(record)
    record.day = d
    record.cashier_id = cashier_id or None
    record.cashier_name = cashier_name.strip() if not cashier_id else ""
    record.cash = as_float(cash)
    record.network = as_float(network)
    record.keta = as_float(keta)
    record.system_sales = as_float(system_sales)
    record.returns = as_float(returns)
    record.shortage_excess = as_float(shortage_excess)
    record.notes = notes.strip()
    db.commit()
    return RedirectResponse("/cashier", status_code=303)


@router.post("/{day_id}/delete")
def cashier_delete(day_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    record = db.get(CashierDay, day_id)
    if record:
        db.delete(record)
        db.commit()
    return redirect_back(request, "/cashier")


# ============================================================
#  إدارة أسماء الكاشيرات
# ============================================================

@router.get("/cashiers", response_class=HTMLResponse)
def cashiers_manage(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    cashiers = db.query(Cashier).order_by(Cashier.name).all()
    ctx = make_context(request, db, user, cashiers=cashiers)
    return render(request, "cashier/cashiers.html", ctx)


@router.post("/cashiers/save")
def cashier_save_name(
    request: Request,
    cashier_id: int = Form(0),
    name: str = Form(...),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request, "/cashier/cashiers")
    row = db.get(Cashier, cashier_id) if cashier_id else None
    if not row:
        row = Cashier(name=name, notes=notes.strip())
        db.add(row)
    else:
        row.name = name
        row.notes = notes.strip()
    db.commit()
    return redirect_back(request, "/cashier/cashiers")


@router.post("/cashiers/{cashier_id}/toggle")
def cashier_toggle(cashier_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(edit)):
    row = db.get(Cashier, cashier_id)
    if row:
        row.is_active = not row.is_active
        db.commit()
    return redirect_back(request, "/cashier/cashiers")


@router.post("/cashiers/{cashier_id}/delete")
def cashier_delete_name(cashier_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(edit)):
    row = db.get(Cashier, cashier_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request, "/cashier/cashiers")


# ============================================================
#  التقرير والتحليل
# ============================================================

@router.get("/report", response_class=HTMLResponse)
def cashier_report(
    request: Request,
    from_date: str = "",
    to_date: str = "",
    cashier_id: int = 0,
    group_by: str = "day",  # day | cashier
    db: Session = Depends(get_db),
    user: User = Depends(reports),
):
    d_from = parse_date(from_date) or date.today() - __import__("datetime").timedelta(days=30)
    d_to = parse_date(to_date) or date.today()

    q = db.query(CashierDay).filter(CashierDay.day >= d_from, CashierDay.day <= d_to)
    if cashier_id:
        q = q.filter(CashierDay.cashier_id == cashier_id)
    days = q.order_by(CashierDay.day, CashierDay.id).all()

    # تجميع حسب اليوم أو حسب الكاشير
    groups: dict = {}
    for d in days:
        key = d.day if group_by == "day" else d.name_display
        g = groups.setdefault(key, {"cash": 0, "network": 0, "keta": 0, "system": 0, "returns": 0, "shortage": 0, "count": 0})
        g["cash"] += d.cash
        g["network"] += d.network
        g["keta"] += d.keta
        g["system"] += d.system_sales
        g["returns"] += d.returns
        g["shortage"] += d.shortage_excess
        g["count"] += 1

    labels = []
    cash_vals, net_vals, keta_vals, sys_vals, ret_vals = [], [], [], [], []
    rows = []
    for key, g in groups.items():
        labels.append(str(key))
        cash_vals.append(round(g["cash"], 2))
        net_vals.append(round(g["network"], 2))
        keta_vals.append(round(g["keta"], 2))
        sys_vals.append(round(g["system"], 2))
        ret_vals.append(round(g["returns"], 2))
        rows.append([str(key), g["count"], round(g["cash"], 2), round(g["network"], 2), round(g["keta"], 2),
                     round(g["system"], 2), round(g["returns"], 2), round(g["shortage"], 2)])

    totals = {
        "cash": sum(cash_vals), "network": sum(net_vals), "keta": sum(keta_vals),
        "system": sum(sys_vals), "returns": sum(ret_vals),
        "shortage": sum(g["shortage"] for g in groups.values()),
        "count": len(days),
    }

    cashiers = db.query(Cashier).filter(Cashier.is_active == True).order_by(Cashier.name).all()  # noqa: E712
    ctx = make_context(
        request, db, user,
        rows=rows, labels=labels, cash_vals=cash_vals, net_vals=net_vals,
        keta_vals=keta_vals, sys_vals=sys_vals, ret_vals=ret_vals, totals=totals,
        group_by=group_by, cashiers=cashiers,
        filters={"from": d_from.isoformat(), "to": d_to.isoformat(), "cashier_id": cashier_id},
        currency=get_settings(db).get("currency", "ج.م"),
    )
    return render(request, "cashier/report.html", ctx)


# ============================================================
#  التصدير
# ============================================================

@router.get("/export")
def cashier_export(
    request: Request,
    fmt: str = "xlsx",
    from_date: str = "",
    to_date: str = "",
    cashier_id: int = 0,
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    d_from = parse_date(from_date) or date.today() - __import__("datetime").timedelta(days=30)
    d_to = parse_date(to_date) or date.today()
    q = db.query(CashierDay).filter(CashierDay.day >= d_from, CashierDay.day <= d_to)
    if cashier_id:
        q = q.filter(CashierDay.cashier_id == cashier_id)
    days = q.order_by(CashierDay.day, CashierDay.id).all()

    columns = [
        ("t", "التاريخ"), ("t", "الكاشير"), ("r", "كاش"), ("r", "شبكة"),
        ("r", "كيتا"), ("r", "مبيعات النظام"), ("r", "مرتجعات"),
        ("r", "العجز/الزيادة"), ("t", "ملاحظات"),
    ]
    rows = [[d.day.isoformat(), d.name_display, d.cash, d.network, d.keta,
             d.system_sales, d.returns, d.shortage_excess, d.notes] for d in days]

    title = "تقرير الكاشير اليومي"
    name = f"cashier_{d_from}_{d_to}.{fmt}"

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
