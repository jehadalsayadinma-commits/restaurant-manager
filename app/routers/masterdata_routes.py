"""البيانات الأساسية الموحدة — تهيئة كل مدخلات النظام في مكان واحد.

تطبيقات الطلبات (مقارنة كيتا)، شركات التوصيل، الكاشيرات، المندوبون،
ومؤشرات الأداء الافتراضية. كل قائمة تُحفظ وتُستخدم مباشرة في وحداتها.
"""

import hashlib
import json
import re
from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..models import Branch, Cashier, Courier, Customer, DeliveryCompany, OrderSource, Setting, Supplier, User
from .deps import require_permission

router = APIRouter()

manage = require_permission("settings.manage")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/data"):
    return RedirectResponse(request.headers.get("referer", default), status_code=303)


def as_float(value) -> float:
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0


def slugify(value: str) -> str:
    """تحويل الاسم إلى مفتاح تقني صالح (حروف وأرقام وشرطات سفلية)."""
    text = value.strip().lower()
    text = re.sub(r"[^a-z0-9_]+", "_", text)
    return text.strip("_")


# ============================================================
#  الصفحة الرئيسية
# ============================================================

@router.get("", response_class=HTMLResponse)
def data_page(request: Request, db: Session = Depends(get_db), user: User = Depends(manage)):
    sources = db.query(OrderSource).order_by(OrderSource.name).all()
    companies = db.query(DeliveryCompany).order_by(DeliveryCompany.name).all()
    cashiers = db.query(Cashier).order_by(Cashier.name).all()
    couriers = db.query(Courier).order_by(Courier.name).all()
    customers = db.query(Customer).order_by(Customer.name).all()
    branches = db.query(Branch).order_by(Branch.name).all()
    suppliers = db.query(Supplier).order_by(Supplier.name).all()

    kpi_row = db.get(Setting, "kpi_templates")
    kpi_templates = []
    if kpi_row and kpi_row.value:
        try:
            kpi_templates = json.loads(kpi_row.value)
        except json.JSONDecodeError:
            kpi_templates = []

    ctx = make_context(
        request, db, user,
        sources=sources, companies=companies, cashiers=cashiers, couriers=couriers,
        customers=customers, branches=branches, suppliers=suppliers,
        kpi_templates=kpi_templates,
        today=date.today().isoformat(),
        currency=get_settings(db).get("currency", "ج.م"),
    )
    return render(request, "data.html", ctx)


# ============================================================
#  تطبيقات الطلبات (مقارنة كيتا والنظام)
# ============================================================

@router.post("/order-sources/save")
def source_save(
    request: Request,
    source_id: int = Form(0),
    name: str = Form(...),
    is_delivery_app: str = Form(""),
    default_commission_pct: str = Form("0"),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    row = db.get(OrderSource, source_id) if source_id else None
    if not row:
        row = OrderSource(name=name)
        db.add(row)
    row.name = name
    row.is_delivery_app = (is_delivery_app == "1")
    row.default_commission_pct = as_float(default_commission_pct)
    row.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request)


@router.post("/order-sources/{source_id}/delete")
def source_delete(source_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    row = db.get(OrderSource, source_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request)


# ============================================================
#  شركات التوصيل
# ============================================================

@router.post("/companies/save")
def company_save(
    request: Request,
    company_id: int = Form(0),
    name: str = Form(...),
    commission_pct: str = Form("0"),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    row = db.get(DeliveryCompany, company_id) if company_id else None
    if not row:
        row = DeliveryCompany(name=name)
        db.add(row)
    row.name = name
    row.commission_pct = as_float(commission_pct)
    row.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request)


@router.post("/companies/{company_id}/delete")
def company_delete(company_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    row = db.get(DeliveryCompany, company_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request)


# ============================================================
#  الكاشيرات
# ============================================================

@router.post("/cashiers/save")
def cashier_save(
    request: Request,
    cashier_id: int = Form(0),
    name: str = Form(...),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    row = db.get(Cashier, cashier_id) if cashier_id else None
    if not row:
        row = Cashier(name=name)
        db.add(row)
    row.name = name
    row.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request)


@router.post("/cashiers/{cashier_id}/delete")
def cashier_delete(cashier_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    row = db.get(Cashier, cashier_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request)


# ============================================================
#  المندوبون
# ============================================================

@router.post("/couriers/save")
def courier_save(
    request: Request,
    courier_id: int = Form(0),
    name: str = Form(...),
    phone: str = Form(""),
    vehicle: str = Form(""),
    base_salary: str = Form("0"),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    row = db.get(Courier, courier_id) if courier_id else None
    if not row:
        row = Courier(name=name)
        db.add(row)
    row.name = name
    row.phone = phone.strip()
    row.vehicle = vehicle.strip()
    row.base_salary = as_float(base_salary)
    row.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request)


@router.post("/couriers/{courier_id}/delete")
def courier_delete(courier_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    row = db.get(Courier, courier_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request)


# ============================================================
#  العملاء
# ============================================================

@router.post("/customers/save")
def customer_save(
    request: Request,
    customer_id: int = Form(0),
    name: str = Form(...),
    phone: str = Form(""),
    address: str = Form(""),
    notes: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    row = db.get(Customer, customer_id) if customer_id else None
    if not row:
        row = Customer(name=name)
        db.add(row)
    row.name = name
    row.phone = phone.strip()
    row.address = address.strip()
    row.notes = notes.strip()
    row.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request)


@router.post("/customers/{customer_id}/delete")
def customer_delete(customer_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    row = db.get(Customer, customer_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request)


# ============================================================
#  الفروع
# ============================================================

@router.post("/branches/save")
def branch_save(
    request: Request,
    branch_id: int = Form(0),
    name: str = Form(...),
    address: str = Form(""),
    phone: str = Form(""),
    notes: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    row = db.get(Branch, branch_id) if branch_id else None
    if not row:
        row = Branch(name=name)
        db.add(row)
    row.name = name
    row.address = address.strip()
    row.phone = phone.strip()
    row.notes = notes.strip()
    row.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request)


@router.post("/branches/{branch_id}/delete")
def branch_delete(branch_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    row = db.get(Branch, branch_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request)


# ============================================================
#  الموردون
# ============================================================

@router.post("/suppliers/save")
def supplier_save(
    request: Request,
    supplier_id: int = Form(0),
    name: str = Form(...),
    phone: str = Form(""),
    address: str = Form(""),
    notes: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    row = db.get(Supplier, supplier_id) if supplier_id else None
    if not row:
        row = Supplier(name=name)
        db.add(row)
    row.name = name
    row.phone = phone.strip()
    row.address = address.strip()
    row.notes = notes.strip()
    row.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request)


@router.post("/suppliers/{supplier_id}/delete")
def supplier_delete(supplier_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    row = db.get(Supplier, supplier_id)
    if row:
        db.delete(row)
        db.commit()
    return redirect_back(request)


# ============================================================
#  مؤشرات الأداء الافتراضية
# ============================================================

@router.post("/kpis/save")
def kpis_save(
    request: Request,
    kpi_key: list[str] = Form(default=[]),
    kpi_label: list[str] = Form(default=[]),
    kpi_type: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    items = []
    seen = set()
    for i, key in enumerate(kpi_key):
        key = slugify(key or "")
        label = (kpi_label[i] if i < len(kpi_label) else "").strip()
        if not label:
            continue
        if not key:
            key = "kpi_" + hashlib.md5(label.encode("utf-8")).hexdigest()[:8]
        if key in seen:
            continue
        seen.add(key)
        items.append({"key": key, "label": label, "type": (kpi_type[i] if i < len(kpi_type) else "money")})

    # احتفظ دائماً بالحد الأدنى من المؤشرات الأساسية
    if not items:
        items = [
            {"key": "sales", "label": "المبيعات", "type": "money"},
            {"key": "cost_of_goods", "label": "تكلفة البضاعة المباعة", "type": "money"},
            {"key": "operating_expenses", "label": "المصروفات التشغيلية", "type": "money"},
            {"key": "gross_profit", "label": "إجمالي الربح", "type": "money"},
            {"key": "net_profit", "label": "صافي الربح", "type": "money"},
        ]

    row = db.get(Setting, "kpi_templates")
    if row:
        row.value = json.dumps(items, ensure_ascii=False)
    else:
        db.add(Setting(key="kpi_templates", value=json.dumps(items, ensure_ascii=False)))
    db.commit()
    return redirect_back(request)
