"""الوحدة 7: المالية — مديونية العملاء ونسبة سداد الموردين.

- سجلات مديونية مرتبطة بفترة (نفس فترات تقرير الأداء).
- العملاء: رصيد بداية + مبيعات - رصيد نهاية = السداد خلال الفترة.
- الموردون: رصيد بداية + مشتريات - رصيد نهاية = المدفوع خلال الفترة،
  ونسبة السداد = المدفوع / (بداية + مشتريات).
- تصدير إكسل/PDF بقسمين.
"""

from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_multi_export, pdf_sections_export
from ..models import Customer, CustomerDebt, Period, Supplier, SupplierDebt, User
from .deps import require_permission

router = APIRouter()

view = require_permission("finance.view")
edit = require_permission("finance.edit")
export = require_permission("finance.export")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/finance"):
    return RedirectResponse(request.headers.get("referer", default), status_code=303)


def as_float(value) -> float:
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0


def currency_of(db: Session) -> str:
    return get_settings(db).get("currency", "ج.م")


def _selected_period(db: Session, period_id: str) -> tuple[Period | None, list[Period]]:
    periods = db.query(Period).order_by(Period.start_date.desc(), Period.id.desc()).all()
    period = None
    if period_id and period_id.isdigit():
        period = db.get(Period, int(period_id))
    if not period:
        period = periods[0] if periods else None
    return period, periods


# ============================================================
#  الصفحة الرئيسية
# ============================================================

@router.get("", response_class=HTMLResponse)
def finance_page(
    request: Request,
    period_id: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    period, periods = _selected_period(db, period_id)

    cq = db.query(CustomerDebt)
    sq = db.query(SupplierDebt)
    if period:
        cq = cq.filter_by(period_id=period.id)
        sq = sq.filter_by(period_id=period.id)
    customer_debts = cq.order_by(CustomerDebt.customer_name).all()
    supplier_debts = sq.order_by(SupplierDebt.supplier_name).all()

    customer_rows = []
    total_customer_opening = total_customer_closing = total_customer_sales = total_customer_paid = 0
    for d in customer_debts:
        paid = d.opening_debt + d.sales_amount - d.closing_debt
        total_customer_opening += d.opening_debt
        total_customer_closing += d.closing_debt
        total_customer_sales += d.sales_amount
        total_customer_paid += paid
        customer_rows.append({"id": d.id, "name": d.customer_name or "—", "opening": d.opening_debt,
                              "sales": d.sales_amount, "closing": d.closing_debt, "paid": paid})

    supplier_rows = []
    total_supplier_opening = total_supplier_closing = total_supplier_purchases = total_supplier_paid = 0
    for d in supplier_debts:
        paid = d.opening_debt + d.purchases_amount - d.closing_debt
        due = d.opening_debt + d.purchases_amount
        ratio = (paid / due * 100) if due else None
        total_supplier_opening += d.opening_debt
        total_supplier_closing += d.closing_debt
        total_supplier_purchases += d.purchases_amount
        total_supplier_paid += paid
        supplier_rows.append({"id": d.id, "name": d.supplier_name or "—", "opening": d.opening_debt,
                              "purchases": d.purchases_amount, "closing": d.closing_debt,
                              "paid": paid, "due": due, "ratio": ratio})

    total_customer_due = total_customer_opening + total_customer_sales
    customer_repay_ratio = (total_customer_paid / total_customer_due * 100) if total_customer_due else None
    total_supplier_due = total_supplier_opening + total_supplier_purchases
    supplier_repay_ratio = (total_supplier_paid / total_supplier_due * 100) if total_supplier_due else None

    customers = db.query(Customer).order_by(Customer.name).all()
    suppliers = db.query(Supplier).order_by(Supplier.name).all()

    ctx = make_context(
        request, db, user,
        periods=periods, period=period,
        customer_rows=customer_rows, supplier_rows=supplier_rows,
        customers=customers, suppliers=suppliers,
        total_customer_opening=total_customer_opening, total_customer_closing=total_customer_closing,
        total_customer_sales=total_customer_sales, total_customer_paid=total_customer_paid,
        customer_repay_ratio=customer_repay_ratio,
        total_supplier_opening=total_supplier_opening, total_supplier_closing=total_supplier_closing,
        total_supplier_purchases=total_supplier_purchases, total_supplier_paid=total_supplier_paid,
        supplier_repay_ratio=supplier_repay_ratio,
        currency=currency_of(db),
    )
    return render(request, "finance/index.html", ctx)


# ============================================================
#  مديونية العملاء
# ============================================================

@router.post("/customers/save")
def customer_debt_save(
    request: Request,
    period_id: int = Form(0),
    debt_id: int = Form(0),
    customer_id: str = Form(""),
    customer_name: str = Form(""),
    opening_debt: str = Form("0"),
    sales_amount: str = Form("0"),
    closing_debt: str = Form("0"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(Period, period_id) if period_id else None
    if not period:
        return redirect_back(request)
    row = db.get(CustomerDebt, debt_id) if debt_id else None
    if not row:
        row = CustomerDebt(period_id=period.id)
        db.add(row)
    cid = customer_id.strip()
    row.customer_id = int(cid) if cid.isdigit() else None
    name = customer_name.strip()
    if cid.isdigit():
        cust = db.get(Customer, int(cid))
        if cust:
            name = cust.name
    row.customer_name = name
    row.opening_debt = as_float(opening_debt)
    row.sales_amount = as_float(sales_amount)
    row.closing_debt = as_float(closing_debt)
    row.notes = notes.strip()
    db.commit()
    return RedirectResponse(f"/finance?period_id={period.id}", status_code=303)


@router.post("/customers/{debt_id}/delete")
def customer_debt_delete(debt_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(edit)):
    row = db.get(CustomerDebt, debt_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request, "/finance")


# ============================================================
#  مديونية الموردين
# ============================================================

@router.post("/suppliers/save")
def supplier_debt_save(
    request: Request,
    period_id: int = Form(0),
    debt_id: int = Form(0),
    supplier_id: str = Form(""),
    supplier_name: str = Form(""),
    opening_debt: str = Form("0"),
    purchases_amount: str = Form("0"),
    closing_debt: str = Form("0"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(Period, period_id) if period_id else None
    if not period:
        return redirect_back(request)
    row = db.get(SupplierDebt, debt_id) if debt_id else None
    if not row:
        row = SupplierDebt(period_id=period.id)
        db.add(row)
    sid = supplier_id.strip()
    row.supplier_id = int(sid) if sid.isdigit() else None
    name = supplier_name.strip()
    if sid.isdigit():
        sup = db.get(Supplier, int(sid))
        if sup:
            name = sup.name
    row.supplier_name = name
    row.opening_debt = as_float(opening_debt)
    row.purchases_amount = as_float(purchases_amount)
    row.closing_debt = as_float(closing_debt)
    row.notes = notes.strip()
    db.commit()
    return RedirectResponse(f"/finance?period_id={period.id}", status_code=303)


@router.post("/suppliers/{debt_id}/delete")
def supplier_debt_delete(debt_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(edit)):
    row = db.get(SupplierDebt, debt_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request, "/finance")


# ============================================================
#  تصدير
# ============================================================

@router.get("/export")
def finance_export(
    request: Request,
    period_id: str = "",
    fmt: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    period, _ = _selected_period(db, period_id)

    cq = db.query(CustomerDebt)
    sq = db.query(SupplierDebt)
    if period:
        cq = cq.filter_by(period_id=period.id)
        sq = sq.filter_by(period_id=period.id)
    customer_debts = cq.order_by(CustomerDebt.customer_name).all()
    supplier_debts = sq.order_by(SupplierDebt.supplier_name).all()

    cust_columns = [
        ("t", "العميل"), ("r", "رصيد بداية"), ("r", "مبيعات الفترة"),
        ("r", "رصيد نهاية"), ("r", "السداد خلال الفترة"),
    ]
    cust_rows = []
    for d in customer_debts:
        paid = d.opening_debt + d.sales_amount - d.closing_debt
        cust_rows.append([d.customer_name or "", d.opening_debt, d.sales_amount, d.closing_debt, round(paid, 2)])

    sup_columns = [
        ("t", "المورد"), ("r", "رصيد بداية"), ("r", "مشتريات الفترة"),
        ("r", "رصيد نهاية"), ("r", "المدفوع"), ("r", "نسبة السداد %"),
    ]
    sup_rows = []
    for d in supplier_debts:
        paid = d.opening_debt + d.purchases_amount - d.closing_debt
        due = d.opening_debt + d.purchases_amount
        ratio = round(paid / due * 100, 1) if due else 0
        sup_rows.append([d.supplier_name or "", d.opening_debt, d.purchases_amount, d.closing_debt, round(paid, 2), ratio])

    title = f"البيانات المالية — {period.name if period else 'كل الفترات'}"

    if fmt == "pdf":
        sections = [
            ("مديونية العملاء", cust_columns, cust_rows),
            ("مديونية الموردين", sup_columns, sup_rows),
        ]
        buf, filename = pdf_sections_export(title, sections, f"finance_{period.id if period else 'all'}.pdf")
        media = "application/pdf"
    else:
        sheets = [
            ("العملاء", title, cust_columns, cust_rows),
            ("الموردون", title, sup_columns, sup_rows),
        ]
        buf, filename = excel_multi_export(title, sheets, f"finance_{period.id if period else 'all'}.xlsx")
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    return Response(
        content=buf.getvalue(),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
