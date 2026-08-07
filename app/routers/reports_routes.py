"""التقرير الشامل — شهري/سنوي.

يجمع في صفحة واحدة:
- قائمة دخل (مبيعات، تكلفة، مصروفات، ربح صافي).
- مؤشرات عالمية مقارنة بنطاقات مرجعية (تكلفة الطعام/العمالة/الهوامش).
- توزيع طرق الدفع من الكاشير اليومي (كاش/شبكة/كيتا).
- أعلى وأقل المنتجات مبيعاً.
- المصروفات حسب الفئة بنسبها من المبيعات.
- تصدير إكسل (متعدد الأوراق) / PDF (متعدد الأقسام).
"""

from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_multi_export, pdf_sections_export
from ..models import CashierDay, Employee, Expense, Period, ProductSale, User
from .deps import require_permission

router = APIRouter()

view = require_permission("reports.view")
export_perm = require_permission("reports.export")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def currency_of(db: Session) -> str:
    return get_settings(db).get("currency", "ج.م")


def kpi_value(period: Period, key: str) -> float | None:
    for k in period.kpis:
        if k.key == key:
            return k.value
    return None


# ============================================================
#  المؤشرات العالمية (نطاقات مرجعية)
# ============================================================

BENCHMARKS = [
    {"key": "food_cost", "label": "نسبة تكلفة الطعام", "lower": 25, "upper": 40, "higher_worse": True,
     "hint": "التكلفة المتوقعة للصنف الخام كنسبة من المبيعات"},
    {"key": "labor_cost", "label": "نسبة تكلفة العمالة", "lower": 20, "upper": 30, "higher_worse": True,
     "hint": "الرواتب والأجور كنسبة من المبيعات"},
    {"key": "gross_margin", "label": "هامش الربح الإجمالي", "lower": 50, "upper": 75, "higher_worse": False,
     "hint": "الربح الإجمالي كنسبة من المبيعات"},
    {"key": "net_margin", "label": "هامش الربح الصافي", "lower": 5, "upper": 20, "higher_worse": False,
     "hint": "صافي الربح كنسبة من المبيعات"},
]


def benchmark_status(actual: float | None, bench: dict) -> str:
    if actual is None:
        return "slate"
    if bench["higher_worse"]:
        if actual <= bench["upper"]:
            return "green"
        if actual <= bench["upper"] * 1.25:
            return "navy"
        return "red"
    if actual >= bench["lower"]:
        return "green"
    if actual >= bench["lower"] * 0.75:
        return "navy"
    return "red"


def _selected_period(db: Session, period_id: str) -> tuple[Period | None, list[Period]]:
    periods = db.query(Period).order_by(Period.start_date.desc(), Period.id.desc()).all()
    period = None
    if period_id and period_id.isdigit():
        period = db.get(Period, int(period_id))
    if not period:
        period = periods[0] if periods else None
    return period, periods


def _build_analysis(db: Session, period: Period) -> dict:
    # ---------- المبيعات ----------
    sales = kpi_value(period, "sales")
    product_total = sum(s.amount for s in period.product_sales)
    if sales is None:
        sales = product_total
    if sales is None:
        sales = 0.0

    returns_total = sum(d.returns for d in db.query(CashierDay).filter(
        CashierDay.day >= period.start_date, CashierDay.day <= period.end_date
    ))

    cogs = kpi_value(period, "cost_of_goods")
    gross_profit = (sales - cogs) if cogs is not None else None

    operating_expenses = sum(e.amount for e in period.expenses)
    net_profit = None
    if gross_profit is not None:
        net_profit = gross_profit - operating_expenses

    # ---------- طرق الدفع ----------
    days = db.query(CashierDay).filter(
        CashierDay.day >= period.start_date, CashierDay.day <= period.end_date
    ).all()
    pay_cash = sum(d.cash for d in days)
    pay_network = sum(d.network for d in days)
    pay_keta = sum(d.keta for d in days)
    pay_total = pay_cash + pay_network + pay_keta
    shortage = sum(d.shortage_excess for d in days)

    # ---------- المنتجات (أعلى/أقل) ----------
    prods = sorted(period.product_sales, key=lambda s: -s.amount)
    top_products = prods[:10]
    least_products = prods[-10:] if len(prods) > 10 else []

    # ---------- المصروفات حسب الفئة ----------
    cat_map: dict = {}
    for e in period.expenses:
        cat = e.category or "بدون فئة"
        cat_map[cat] = cat_map.get(cat, 0) + e.amount
    expense_cats = sorted(
        ({"category": c, "total": v, "pct": (v / sales * 100) if sales else 0} for c, v in cat_map.items()),
        key=lambda r: -r["total"],
    )

    # ---------- المؤشرات العالمية ----------
    labor_cost = sum(emp.salary for emp in db.query(Employee).filter_by(is_active=True))
    indicators = []
    for bench in BENCHMARKS:
        if bench["key"] == "food_cost":
            actual = (cogs / sales * 100) if sales and cogs is not None else None
        elif bench["key"] == "labor_cost":
            actual = (labor_cost / sales * 100) if sales and labor_cost else None
        elif bench["key"] == "gross_margin":
            actual = (gross_profit / sales * 100) if sales and gross_profit is not None else None
        else:
            actual = (net_profit / sales * 100) if sales and net_profit is not None else None
        indicators.append({
            "label": bench["label"],
            "hint": bench["hint"],
            "actual": round(actual, 1) if actual is not None else None,
            "range": f"{bench['lower']}% – {bench['upper']}%",
            "status": benchmark_status(actual, bench),
        })

    return {
        "sales": sales, "returns": returns_total, "net_sales": sales - returns_total,
        "cogs": cogs, "gross_profit": gross_profit,
        "operating_expenses": operating_expenses, "net_profit": net_profit,
        "pay_cash": pay_cash, "pay_network": pay_network, "pay_keta": pay_keta, "pay_total": pay_total,
        "shortage": shortage,
        "top_products": top_products, "least_products": least_products,
        "expense_cats": expense_cats, "indicators": indicators,
        "days_count": len(days), "products_count": len(prods), "expense_total": operating_expenses,
    }


# ============================================================
#  صفحة التقرير
# ============================================================

@router.get("", response_class=HTMLResponse)
def comprehensive_report(
    request: Request,
    period_id: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(view),
):
    period, periods = _selected_period(db, period_id)
    if not period:
        ctx = make_context(request, db, user, periods=periods, period=None, empty=True)
        return render(request, "reports/comprehensive.html", ctx)

    analysis = _build_analysis(db, period)

    ctx = make_context(
        request, db, user,
        periods=periods, period=period, empty=False, currency=currency_of(db),
        **analysis,
        donut_labels=["كاش", "شبكة", "كيتا"],
        donut_vals=[round(analysis["pay_cash"], 2), round(analysis["pay_network"], 2), round(analysis["pay_keta"], 2)],
        exp_labels=[c["category"] for c in analysis["expense_cats"]],
        exp_vals=[round(c["total"], 2) for c in analysis["expense_cats"]],
    )
    return render(request, "reports/comprehensive.html", ctx)


# ============================================================
#  تصدير
# ============================================================

@router.get("/export")
def comprehensive_export(
    request: Request,
    period_id: str = "",
    fmt: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(export_perm),
):
    period, _ = _selected_period(db, period_id)
    if not period:
        return Response(status_code=303, headers={"Location": "/reports"})
    a = _build_analysis(db, period)

    income_rows = [
        ["إجمالي المبيعات", a["sales"]],
        ["المرتجعات", -a["returns"]],
        ["صافي المبيعات", a["net_sales"]],
        ["تكلفة البضاعة المباعة", -a["cogs"] if a["cogs"] is not None else ""],
        ["إجمالي الربح", a["gross_profit"] if a["gross_profit"] is not None else ""],
        ["المصروفات التشغيلية", -a["operating_expenses"]],
        ["صافي الربح", a["net_profit"] if a["net_profit"] is not None else ""],
    ]
    income_columns = [("t", "البند"), ("r", "المبلغ")]

    pay_rows = [
        ["كاش", a["pay_cash"]], ["شبكة", a["pay_network"]],
        ["كيتا", a["pay_keta"]], ["إجمالي المدفوعات", a["pay_total"]],
    ]
    pay_columns = [("t", "طريقة الدفع"), ("r", "المبلغ")]

    ind_columns = [("t", "المؤشر"), ("t", "النطاق المرجعي"), ("t", "القيمة الفعلية")]
    ind_rows = [[i["label"], i["range"], f"{i['actual']}%" if i["actual"] is not None else "—"] for i in a["indicators"]]

    prod_columns = [("t", "المنتج"), ("r", "الكمية"), ("r", "المبلغ")]
    prod_rows = [[s.product_name, s.quantity, s.amount] for s in period.product_sales]
    prod_rows.sort(key=lambda r: -r[2])

    exp_columns = [("t", "الفئة"), ("r", "المبلغ"), ("r", "النسبة %")]
    exp_rows = [[c["category"], c["total"], round(c["pct"], 1)] for c in a["expense_cats"]]

    title = f"التقرير الشامل — {period.name}"

    if fmt == "pdf":
        sections = [
            ("قائمة الدخل", income_columns, income_rows),
            ("طرق الدفع", pay_columns, pay_rows),
            ("المؤشرات العالمية", ind_columns, ind_rows),
            ("أعلى وأقل المبيعات", prod_columns, prod_rows),
            ("المصروفات", exp_columns, exp_rows),
        ]
        buf, filename = pdf_sections_export(title, sections, f"report_{period.id}.pdf")
        media = "application/pdf"
    else:
        sheets = [
            ("قائمة الدخل", title, income_columns, income_rows),
            ("طرق الدفع", title, pay_columns, pay_rows),
            ("المؤشرات", title, ind_columns, ind_rows),
            ("المنتجات", title, prod_columns, prod_rows),
            ("المصروفات", title, exp_columns, exp_rows),
        ]
        buf, filename = excel_multi_export(title, sheets, f"report_{period.id}.xlsx")
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    return Response(
        content=buf.getvalue(),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
