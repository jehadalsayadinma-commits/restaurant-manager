"""الوحدة 2: تقرير الأداء الشامل — الفترات والمؤشرات والمصروفات ومبيعات المنتجات.

- إدارة فترات (شهر/ربع/نصف سنة/سنة) بحرية.
- مؤشرات أداء مرنة (مفتاح/قيمة) قابلة للتخصيص.
- مصروفات بفئات لتتبع التكرار وتحليل النسب.
- مبيعات منتجات لتحليل الأكثر/الأقل مبيعاً.
- استيراد من إكسل/CSV/PDF مع تعيين مرن للأعمدة.
- مقارنة فترات متعددة جنباً إلى جنب.
- تصدير إكسل/PDF.
"""

import json
import re
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..config import BASE_DIR
from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_export, excel_multi_export, pdf_export, pdf_sections_export
from ..models import Expense, KpiEntry, Period, ProductSale, User
from .deps import require_permission

router = APIRouter()

view = require_permission("performance.view")
edit = require_permission("performance.edit")
delete = require_permission("performance.delete")
import_perm = require_permission("performance.import")
export_perm = require_permission("performance.export")
compare_perm = require_permission("performance.compare")

TMP_DIR = BASE_DIR / "tmp" / "imports"
TMP_DIR.mkdir(parents=True, exist_ok=True)


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/performance"):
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


def load_kpi_templates(db: Session) -> list[dict]:
    raw = get_settings(db).get("kpi_templates", "")
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except (TypeError, json.JSONDecodeError):
        return []


def kpi_type_map(templates: list[dict]) -> dict:
    return {t.get("key"): t.get("type", "money") for t in templates}


def currency_of(db: Session) -> str:
    return get_settings(db).get("currency", "ج.م")


# ============================================================
#  قائمة الفترات
# ============================================================

@router.get("", response_class=HTMLResponse)
def performance_list(request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    periods = db.query(Period).order_by(Period.start_date.desc(), Period.id.desc()).all()
    for p in periods:
        p._total_expenses = sum(e.amount for e in p.expenses)
        p._total_sales = sum(s.amount for s in p.product_sales)
        p._kpi_count = len(p.kpis)
    ctx = make_context(
        request, db, user,
        periods=periods, currency=currency_of(db),
        total_periods=len(periods),
    )
    return render(request, "performance/list.html", ctx)


# ============================================================
#  إنشاء / تعديل / حذف فترة
# ============================================================

@router.get("/new", response_class=HTMLResponse)
def period_new(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    ctx = make_context(request, db, user, period=None, today=date.today().isoformat())
    return render(request, "performance/form.html", ctx)


@router.get("/{period_id}/edit", response_class=HTMLResponse)
def period_edit(period_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    period = db.get(Period, period_id)
    if not period:
        return RedirectResponse("/performance", status_code=303)
    ctx = make_context(request, db, user, period=period, today=date.today().isoformat())
    return render(request, "performance/form.html", ctx)


@router.post("/save")
def period_save(
    request: Request,
    period_id: int = Form(0),
    name: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(...),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(Period, period_id) if period_id else None
    if not period:
        period = Period()
        db.add(period)
    period.name = name.strip() or "فترة بدون اسم"
    period.start_date = parse_date(start_date, date.today())
    period.end_date = parse_date(end_date, period.start_date) or period.start_date
    if period.end_date < period.start_date:
        period.end_date = period.start_date
    period.notes = notes.strip()
    db.commit()
    return RedirectResponse(f"/performance/{period.id}", status_code=303)


@router.post("/{period_id}/delete")
def period_delete(period_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    period = db.get(Period, period_id)
    if period:
        db.delete(period)
        db.commit()
    return redirect_back(request, "/performance")


# ============================================================
#  حفظ المؤشرات دفعة واحدة
# ============================================================

@router.post("/{period_id}/kpis/save")
def kpis_save(
    period_id: int,
    request: Request,
    kpi_key: list[str] = Form(default=[]),
    kpi_label: list[str] = Form(default=[]),
    kpi_value: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(Period, period_id)
    if not period:
        return RedirectResponse("/performance", status_code=303)
    existing = {k.key: k for k in period.kpis}
    submitted = set()
    for i, key in enumerate(kpi_key):
        key = (key or "").strip()
        label = (kpi_label[i] if i < len(kpi_label) else "").strip()
        if not key:
            key = _slugify(label) or ("kpi_" + _stable_hash(label))
        if not key:
            continue
        submitted.add(key)
        value = as_float(kpi_value[i] if i < len(kpi_value) else 0)
        entry = existing.get(key)
        if entry:
            entry.label = label
            entry.value = value
        else:
            db.add(KpiEntry(period_id=period.id, key=key, label=label, value=value))
    for key, entry in existing.items():
        if key not in submitted:
            db.delete(entry)
    db.commit()
    return redirect_back(request, f"/performance/{period_id}")


# ============================================================
#  المصروفات (إضافة / حذف)
# ============================================================

@router.post("/{period_id}/expenses/add")
def expense_add(
    period_id: int,
    request: Request,
    category: str = Form(""),
    description: str = Form(""),
    amount: str = Form("0"),
    expense_date: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(Period, period_id)
    if period:
        db.add(Expense(
            period_id=period.id,
            category=(category or "أخرى").strip(),
            description=description.strip(),
            amount=as_float(amount),
            expense_date=parse_date(expense_date) or period.start_date,
        ))
        db.commit()
    return redirect_back(request, f"/performance/{period_id}")


@router.post("/{period_id}/expenses/{exp_id}/delete")
def expense_delete(period_id: int, exp_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(edit)):
    expense = db.get(Expense, exp_id)
    if expense:
        db.delete(expense)
        db.commit()
    return redirect_back(request, f"/performance/{period_id}")


# ============================================================
#  مبيعات المنتجات (إضافة / حذف)
# ============================================================

@router.post("/{period_id}/products/add")
def product_add(
    period_id: int,
    request: Request,
    product_name: str = Form(""),
    quantity: str = Form("0"),
    amount: str = Form("0"),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(Period, period_id)
    if period and product_name.strip():
        db.add(ProductSale(
            period_id=period.id,
            product_name=product_name.strip(),
            quantity=as_float(quantity),
            amount=as_float(amount),
        ))
        db.commit()
    return redirect_back(request, f"/performance/{period_id}")


@router.post("/{period_id}/products/{prod_id}/delete")
def product_delete(period_id: int, prod_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(edit)):
    sale = db.get(ProductSale, prod_id)
    if sale:
        db.delete(sale)
        db.commit()
    return redirect_back(request, f"/performance/{period_id}")


# ============================================================
#  استيراد من ملف (إكسل / CSV / PDF) — بمرونة تعيين الأعمدة
# ============================================================

def _read_file_rows(path: Path) -> list[list[str]]:
    """قراءة ملف إلى صفوف (كل صف قائمة خلايا نصية)."""
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        import pandas as pd
        df = pd.read_excel(path, dtype=str)
        df = df.where(df.notna(), None)
        rows = [[("" if c is None else str(c).strip()) for c in list(r)] for r in df.values]
        headers = [str(c) for c in df.columns]
        return [headers] + rows
    if suffix == ".csv":
        import csv
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            rows = [list(r) for r in csv.reader(f)]
        return rows
    if suffix == ".pdf":
        import pdfplumber
        rows = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables() or []
                for table in tables:
                    for row in table:
                        rows.append([("" if c is None else str(c).strip()) for c in row])
        if not rows:
            # لا توجد جداول — نقرأ النص سطراً سطراً ونقسم على المسافات
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    text = page.extract_text() or ""
                    for line in text.splitlines():
                        cells = [c.strip() for c in line.split() if c.strip()]
                        if cells:
                            rows.append(cells)
        return rows
    return []


_FIELD_ALIASES = {
    "key": ["مفتاح", "كود", "الرمز", "الرقم", "key", "code", "id"],
    "label": ["البيان", "المؤشر", "البند", "الاسم", "اسم المؤشر", "العنوان", "label", "item", "name", "kpi"],
    "value": ["القيمة", "المبلغ", "القيمة المالية", "الاجمالي", "الإجمالي", "value", "amount", "total"],
    "category": ["الفئة", "التصنيف", "النوع", "القسم", "category", "type", "group"],
    "description": ["الوصف", "البيان", "التفاصيل", "ملاحظات", "description", "details", "notes"],
    "amount": ["المبلغ", "القيمة", "التكلفة", "amount", "cost", "value"],
    "date": ["التاريخ", "اليوم", "date", "day"],
    "product": ["المنتج", "الصنف", "اسم المنتج", "product", "item"],
    "quantity": ["الكمية", "العدد", "quantity", "qty", "count"],
}


def _guess_field(headers: list[str]) -> dict:
    """تخمين أي عمود يمثل أي حقل بناءً على الاسم."""
    mapping: dict = {}
    for field, aliases in _FIELD_ALIASES.items():
        for i, h in enumerate(headers):
            hl = h.strip().lower()
            for alias in aliases:
                if hl == alias.lower() or (len(alias) > 3 and alias.lower() in hl):
                    mapping[field] = i
                    break
            if field in mapping:
                break
    return mapping


@router.get("/import", response_class=HTMLResponse)
def import_page(request: Request, period_id: int = 0, db: Session = Depends(get_db), user: User = Depends(import_perm)):
    periods = db.query(Period).order_by(Period.start_date.desc()).all()
    ctx = make_context(request, db, user, periods=periods, selected_period_id=period_id)
    return render(request, "performance/import.html", ctx)


@router.post("/import/preview", response_class=HTMLResponse)
async def import_preview(
    request: Request,
    period_id: int = Form(...),
    target_type: str = Form(...),  # kpi | expense | product
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(import_perm),
):
    period = db.get(Period, period_id)
    if not period:
        return RedirectResponse("/performance/import", status_code=303)
    if not file.filename:
        return RedirectResponse("/performance/import", status_code=303)
    suffix = Path(file.filename).suffix.lower()
    token = uuid.uuid4().hex
    path = TMP_DIR / f"{token}{suffix}"
    path.write_bytes(await file.read())

    all_rows = _read_file_rows(path)
    if not all_rows:
        return RedirectResponse("/performance/import", status_code=303)

    headers = all_rows[0]
    data_rows = [r for r in all_rows[1:] if any(str(c).strip() for c in r)]
    guess = _guess_field(headers)

    fields = {
        "kpi": ["key", "label", "value"],
        "expense": ["category", "description", "amount", "date"],
        "product": ["product", "quantity", "amount"],
    }[target_type]

    preview = data_rows[:10]
    ctx = make_context(
        request, db, user,
        period=period, token=token, target_type=target_type, headers=headers,
        fields=fields, guess=guess, preview=preview, total_rows=len(data_rows),
    )
    return render(request, "performance/import_preview.html", ctx)


@router.post("/import/apply")
def import_apply(
    request: Request,
    period_id: int = Form(...),
    token: str = Form(...),
    target_type: str = Form(...),
    has_header: str = Form("1"),
    key_col: int = Form(-1),
    label_col: int = Form(-1),
    value_col: int = Form(-1),
    category_col: int = Form(-1),
    description_col: int = Form(-1),
    amount_col: int = Form(-1),
    date_col: int = Form(-1),
    product_col: int = Form(-1),
    quantity_col: int = Form(-1),
    db: Session = Depends(get_db),
    _: User = Depends(import_perm),
):
    period = db.get(Period, period_id)
    if not period:
        return RedirectResponse("/performance", status_code=303)

    files = list(TMP_DIR.glob(f"{token}.*"))
    if not files:
        return RedirectResponse("/performance/import", status_code=303)
    path = files[0]
    all_rows = _read_file_rows(path)
    path.unlink(missing_ok=True)

    if not all_rows:
        return RedirectResponse("/performance/import", status_code=303)

    # skip first row if it's a header
    rows = all_rows
    if has_header == "1":
        rows = all_rows[1:]

    def col(index: int):
        return index if index >= 0 else None

    def val(row: list[str], index: int | None):
        return row[index].strip() if index is not None and index < len(row) else ""

    imported_kpis = imported_expenses = imported_products = 0
    currency = currency_of(db)

    if target_type == "kpi":
        for row in rows:
            label = val(row, col(label_col)) or val(row, col(key_col))
            if not label:
                continue
            value = as_float(val(row, col(value_col)))
            key = val(row, col(key_col)) or _slugify(label)
            entry = db.query(KpiEntry).filter_by(period_id=period.id, key=key).first()
            if entry:
                entry.value = value
                entry.label = label
            else:
                db.add(KpiEntry(period_id=period.id, key=key, label=label, value=value))
            imported_kpis += 1

    elif target_type == "expense":
        for row in rows:
            amount = as_float(val(row, col(amount_col)))
            if amount == 0 and not val(row, col(category_col)):
                continue
            db.add(Expense(
                period_id=period.id,
                category=val(row, col(category_col)) or "أخرى",
                description=val(row, col(description_col)),
                amount=amount,
                expense_date=parse_date(val(row, col(date_col))) or period.start_date,
            ))
            imported_expenses += 1

    elif target_type == "product":
        for row in rows:
            product = val(row, col(product_col))
            if not product:
                continue
            db.add(ProductSale(
                period_id=period.id,
                product_name=product,
                quantity=as_float(val(row, col(quantity_col))),
                amount=as_float(val(row, col(amount_col))),
            ))
            imported_products += 1

    db.commit()

    counts = {
        "kpi": imported_kpis, "expense": imported_expenses, "product": imported_products,
    }
    request.session["flash"] = f"تم استيراد {counts[target_type]} سجلات بنجاح"
    return RedirectResponse(f"/performance/{period_id}", status_code=303)


def _slugify(text: str) -> str:
    text = re.sub(r"[\s_\-]+", "_", str(text).strip())
    return re.sub(r"[^\w\u0600-\u06FF]", "", text) or ""


def _stable_hash(text: str) -> str:
    """مفتاح ثابت من نص عربي (md5 مختصر) كبديل عند غياب المفتاح."""
    import hashlib
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()[:8]


# ============================================================
#  مقارنة الفترات
# ============================================================

@router.get("/compare", response_class=HTMLResponse)
def compare_page(
    request: Request,
    ids: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(compare_perm),
):
    periods = db.query(Period).order_by(Period.start_date, Period.id).all()
    if ids:
        id_list = [int(x) for x in ids.split(",") if x.isdigit()]
        selected = [p for p in periods if p.id in id_list]
    else:
        selected = periods[-2:] if len(periods) >= 2 else periods[-1:]

    if not selected:
        ctx = make_context(request, db, user, periods=periods, selected=selected, empty=True)
        return render(request, "performance/compare.html", ctx)

    # جمع كل مفاتيح المؤشرات عبر الفترات المحددة
    templates = load_kpi_templates(db)
    kpi_type = kpi_type_map(templates)
    template_order = {t.get("key"): i for i, t in enumerate(templates)}

    keys: dict = {}
    for p in selected:
        for k in p.kpis:
            keys.setdefault(k.key, {"label": k.label or k.key, "type": kpi_type.get(k.key, "money")})
    def sort_key(item):
        k = item[0]
        return (template_order.get(k, 999), k)
    ordered_keys = sorted(keys.items(), key=sort_key)

    kpi_rows = []
    kpi_chart_labels = [p.name for p in selected]
    for key, meta in ordered_keys:
        values = []
        for p in selected:
            entry = next((k for k in p.kpis if k.key == key), None)
            values.append(entry.value if entry else None)
        kpi_rows.append({"key": key, "label": meta["label"], "type": meta["type"], "vals": values})

    # فئات المصروفات عبر الفترات
    cat_map: dict = {}
    for p in selected:
        for e in p.expenses:
            c = e.category or "بدون فئة"
            cat_map.setdefault(c, {p.id: 0})
            cat_map[c][p.id] = cat_map[c].get(p.id, 0) + e.amount
    expense_rows = sorted(
        ({"category": c, "vals": [v.get(p.id, 0) for p in selected]} for c, v in cat_map.items()),
        key=lambda r: -sum(r["vals"]),
    )

    # أفضل المنتجات مبيعاً (إجمالي مبلغ عبر الفترات)
    prod_map: dict = {}
    for p in selected:
        for s in p.product_sales:
            rec = prod_map.setdefault(s.product_name, {})
            rec.setdefault(p.id, {"qty": 0, "amount": 0})
            rec[p.id]["qty"] += s.quantity
            rec[p.id]["amount"] += s.amount
    product_rows = [
        {"product": name, "vals": [v.get(p.id, {"qty": 0, "amount": 0}) for p in selected],
         "total": sum(v.get(p.id, {"qty": 0, "amount": 0})["amount"] for p in selected)}
        for name, v in prod_map.items()
    ]
    product_rows.sort(key=lambda r: -r["total"])
    top_products = product_rows[:10]
    least_products = product_rows[-10:] if len(product_rows) > 10 else []

    ctx = make_context(
        request, db, user,
        periods=periods, selected=selected, empty=False,
        kpi_rows=kpi_rows, expense_rows=expense_rows,
        product_rows=product_rows, top_products=top_products, least_products=least_products,
        chart_labels=kpi_chart_labels, currency=currency_of(db),
        selected_ids=",".join(str(p.id) for p in selected),
    )
    return render(request, "performance/compare.html", ctx)


# ============================================================
#  تحليل المصروفات
# ============================================================

@router.get("/expenses", response_class=HTMLResponse)
def expenses_analysis(
    request: Request,
    ids: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    periods = db.query(Period).order_by(Period.start_date, Period.id).all()
    if ids:
        id_list = [int(x) for x in ids.split(",") if x.isdigit()]
        selected = [p for p in periods if p.id in id_list]
    else:
        selected = periods

    cat_map: dict = {}
    for p in selected:
        for e in p.expenses:
            key = e.category or "بدون فئة"
            rec = cat_map.setdefault(key, {"total": 0, "count": 0, "periods": set(), "entries": []})
            rec["total"] += e.amount
            rec["count"] += 1
            rec["periods"].add(p.id)
            rec["entries"].append({"description": e.description, "amount": e.amount, "date": e.expense_date, "period": p.name})

    grand_total = sum(r["total"] for r in cat_map.values())
    rows = []
    for cat, rec in cat_map.items():
        rows.append({
            "category": cat,
            "total": rec["total"],
            "count": rec["count"],
            "periods_count": len(rec["periods"]),
            "recurring": len(rec["periods"]) > 1,
            "pct": (rec["total"] / grand_total * 100) if grand_total else 0,
            "entries": rec["entries"],
        })
    rows.sort(key=lambda r: -r["total"])

    chart_labels = [r["category"] for r in rows]
    chart_vals = [round(r["total"], 2) for r in rows]

    ctx = make_context(
        request, db, user,
        periods=periods, selected=selected, rows=rows,
        grand_total=grand_total, currency=currency_of(db),
        chart_labels=chart_labels, chart_vals=chart_vals,
        selected_ids=",".join(str(p.id) for p in selected),
    )
    return render(request, "performance/expenses.html", ctx)


# ============================================================
#  تصدير فترة واحدة (إكسل متعدد الأوراق / PDF متعدد الأقسام)
# ============================================================

@router.get("/{period_id}/export")
def period_export(
    period_id: int,
    request: Request,
    fmt: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(export_perm),
):
    period = db.get(Period, period_id)
    if not period:
        return RedirectResponse("/performance", status_code=303)
    currency = currency_of(db)

    kpi_columns = [("t", "البيان"), ("r", "القيمة")]
    kpi_rows = [[k.label or k.key, k.value] for k in period.kpis]
    kpi_rows = sorted(kpi_rows, key=lambda r: str(r[0]))

    exp_columns = [("t", "الفئة"), ("t", "الوصف"), ("r", "المبلغ"), ("t", "التاريخ")]
    exp_rows = [[e.category, e.description, e.amount, (e.expense_date.isoformat() if e.expense_date else "")] for e in period.expenses]

    prod_columns = [("t", "المنتج"), ("r", "الكمية"), ("r", "المبلغ")]
    prod_rows = [[s.product_name, s.quantity, s.amount] for s in period.product_sales]

    title = f"تقرير الأداء — {period.name}"

    if fmt == "pdf":
        sections = [
            ("المؤشرات", kpi_columns, kpi_rows),
            ("المصروفات", exp_columns, exp_rows),
            ("مبيعات المنتجات", prod_columns, prod_rows),
        ]
        buf, filename = pdf_sections_export(title, sections, f"performance_{period.id}.pdf")
        media = "application/pdf"
    else:
        sheets = [
            ("المؤشرات", title, kpi_columns, kpi_rows),
            ("المصروفات", title, exp_columns, exp_rows),
            ("مبيعات المنتجات", title, prod_columns, prod_rows),
        ]
        buf, filename = excel_multi_export(title, sheets, f"performance_{period.id}.xlsx")
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    return Response(
        content=buf.getvalue(),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ============================================================
#  صفحة تفاصيل الفترة (مؤشرات + مصروفات + مبيعات)
#  (تُعرّف في النهاية حتى لا تحجب المسارات الثابتة مثل /compare)
# ============================================================

@router.get("/{period_id}", response_class=HTMLResponse)
def period_detail(period_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    period = db.get(Period, period_id)
    if not period:
        return RedirectResponse("/performance", status_code=303)
    templates = load_kpi_templates(db)
    kpi_type = kpi_type_map(templates)
    existing = {k.key: k for k in period.kpis}
    template_keys = [t.get("key") for t in templates if t.get("key")]
    extra_keys = [k for k in existing if k not in template_keys]
    kpi_rows = []
    for t in templates:
        key = t.get("key")
        entry = existing.get(key)
        kpi_rows.append({
            "key": key,
            "label": entry.label if entry else t.get("label", key),
            "value": entry.value if entry else "",
            "type": t.get("type", "money"),
        })
    for key in extra_keys:
        entry = existing[key]
        kpi_rows.append({
            "key": key,
            "label": entry.label or key,
            "value": entry.value,
            "type": kpi_type.get(key, "money"),
        })
    total_expenses = sum(e.amount for e in period.expenses)
    by_category: dict = {}
    for e in period.expenses:
        by_category[e.category or "بدون فئة"] = by_category.get(e.category or "بدون فئة", 0) + e.amount
    ctx = make_context(
        request, db, user,
        period=period, kpi_rows=kpi_rows, currency=currency_of(db),
        total_expenses=total_expenses, by_category=sorted(by_category.items(), key=lambda x: -x[1]),
        kpi_type=kpi_type,
    )
    return render(request, "performance/detail.html", ctx)
