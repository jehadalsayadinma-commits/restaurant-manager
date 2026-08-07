"""لوحة التحكم الرئيسية الموحدة — نظرة سريعة على كل وحدات النظام.

تدعم اختيار النطاق الزمني (7/30/90 يوم، هذا الشهر، الكل) مع مقارنة
الفترة السابقة، وبيانات رسوم احترافية قابلة للتصدير PDF/صورة.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..models import (
    CashierDay,
    Courier,
    DeliveryOrder,
    Ingredient,
    KpiEntry,
    Order,
    OrderSource,
    Period,
    Product,
    ProductSale,
    StockPeriod,
    User,
)
from .deps import require_login

router = APIRouter()

RANGE_PRESETS = {
    "7": ("آخر 7 أيام", lambda t: t - timedelta(days=6)),
    "30": ("آخر 30 يوم", lambda t: t - timedelta(days=29)),
    "90": ("آخر 90 يوم", lambda t: t - timedelta(days=89)),
    "month": ("هذا الشهر", lambda t: t.replace(day=1)),
    "all": ("كل الفترات", lambda t: None),
}


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def trend(cur: float, prev: float) -> float | None:
    """نسبة التغير بين الفترتين، أو None إذا لم تتوفر مقارنة."""
    if prev is None or prev == 0:
        return None
    return round((cur - prev) / abs(prev) * 100, 1)


def resolve_range(request: Request) -> tuple[date | None, date, date, str, str]:
    """يعيد (since، prev_start، prev_end، التسمية، مفتاح النطاق)."""
    key = request.query_params.get("range", "30")
    label, fn = RANGE_PRESETS.get(key, RANGE_PRESETS["30"])
    today = date.today()
    since = fn(today)
    if since is None:
        return None, today, today, label, key
    length = (today - since).days + 1
    prev_end = since - timedelta(days=1)
    prev_start = prev_end - timedelta(days=length - 1)
    return since, prev_start, prev_end, label, key


def latest_stock_value(db: Session) -> tuple[float, str]:
    """قيمة رصيد النهاية لأحدث فترة جرد مع اسم الفترة."""
    period = db.query(StockPeriod).order_by(StockPeriod.start_date.desc(), StockPeriod.id.desc()).first()
    if not period:
        return 0, ""
    ing_map = {i.id: i for i in db.query(Ingredient).all()}
    value = 0.0
    for it in period.items:
        ing = ing_map.get(it.ingredient_id)
        value += it.closing_qty * (ing.cost_per_unit if ing else 0)
    return round(value, 2), period.name


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db), user: User = Depends(require_login)):
    ctx = make_context(request, db, user)
    currency = get_settings(db).get("currency", "ج.م")
    ctx["currency"] = currency

    since, prev_start, prev_end, range_label, range_key = resolve_range(request)
    today = date.today()
    ctx["range_label"] = range_label
    ctx["range_key"] = range_key
    ctx["range_presets"] = list(RANGE_PRESETS.keys())
    ctx["report"] = {
        "company": get_settings(db).get("company_name", "مطعمي"),
        "range_label": range_label,
        "from_label": str(since) if since else "بداية السجلات",
        "to_label": str(today),
        "generated": f"{today:%Y-%m-%d %H:%M}",
    }

    def in_period(day_col, start, end, since_only):
        if since_only and start is None:
            return True
        if since_only:
            return day_col >= start
        return (day_col >= start) & (day_col <= end)

    # ---------- الكاشير اليومي ----------
    if user.has_permission("cashier.view"):
        def cashier_agg(start, end, since_only):
            q = (
                db.query(
                    func.count(CashierDay.id),
                    func.coalesce(func.sum(CashierDay.cash), 0),
                    func.coalesce(func.sum(CashierDay.network), 0),
                    func.coalesce(func.sum(CashierDay.keta), 0),
                    func.coalesce(func.sum(CashierDay.returns), 0),
                    func.coalesce(func.sum(CashierDay.shortage_excess), 0),
                )
                .filter(in_period(CashierDay.day, start, end, since_only))
                .first()
            )
            return q

        q = cashier_agg(since, today, True)
        total = q[1] + q[2] + q[3]
        prev_total = 0.0
        if since:
            p = cashier_agg(prev_start, prev_end, False)
            prev_total = p[1] + p[2] + p[3]
        ctx["cashier_stats"] = {
            "entries": q[0],
            "cash": q[1],
            "network": q[2],
            "keta": q[3],
            "returns": q[4],
            "shortage": q[5],
            "total": total,
            "trend": trend(total, prev_total),
        }
        days = (
            db.query(CashierDay.day, func.sum(CashierDay.cash + CashierDay.network + CashierDay.keta))
            .filter(CashierDay.day >= since if since else True)
            .group_by(CashierDay.day)
            .order_by(CashierDay.day)
            .all()
        )
        ctx["cashier_chart"] = {"labels": [str(d) for d, _ in days], "data": [float(v) for _, v in days]}

    # ---------- مقارنة الطلبات ----------
    if user.has_permission("orders.view"):
        orders = db.query(Order).filter(Order.order_date >= since if since else True).all()
        total = sum(o.total for o in orders)
        prev_total = 0.0
        if since:
            prev = db.query(Order).filter(Order.order_date >= prev_start, Order.order_date <= prev_end).all()
            prev_total = sum(o.total for o in prev)
        ctx["orders_stats"] = {
            "count": len(orders),
            "subtotal": sum(o.subtotal for o in orders),
            "commission": sum(o.commission for o in orders),
            "total": total,
            "trend": trend(total, prev_total),
        }

        # توزيع حسب المصدر (دائري)
        sources = db.query(OrderSource).order_by(OrderSource.name).all()
        src_totals: dict = {}
        for o in orders:
            name = "أخرى"
            for s in sources:
                if s.id == o.source_id:
                    name = s.name
                    break
            t = src_totals.setdefault(name, {"total": 0.0, "count": 0})
            t["total"] += o.total
            t["count"] += 1
        ctx["orders_chart"] = {
            "labels": list(src_totals.keys()),
            "data": [t["total"] for t in src_totals.values()],
            "counts": [t["count"] for t in src_totals.values()],
        }

        # الاتجاه اليومي (مساحة)
        daily = (
            db.query(Order.order_date, func.sum(Order.total))
            .filter(Order.order_date >= since if since else True)
            .group_by(Order.order_date)
            .order_by(Order.order_date)
            .all()
        )
        ctx["orders_daily"] = {"labels": [str(d) for d, _ in daily], "data": [float(v) for _, v in daily]}

        recent_orders = db.query(Order).order_by(Order.order_date.desc(), Order.id.desc()).limit(6).all()
        src_map = {s.id: s for s in sources}
        ctx["recent_orders"] = [
            {"order": o, "source": src_map.get(o.source_id)} for o in recent_orders
        ]

    # ---------- التوصيل ----------
    if user.has_permission("delivery.view"):
        def deliv_agg(start, end, since_only):
            rows = db.query(DeliveryOrder).filter(in_period(DeliveryOrder.order_date, start, end, since_only)).all()
            fees = sum(o.delivery_fee_collected for o in rows)
            costs = sum(o.courier_cost + o.fuel_cost + o.commission for o in rows)
            return len(rows), fees, costs, fees - costs

        cnt, fees, costs, net = deliv_agg(since, today, True)
        prev_net = 0.0
        if since:
            prev_net = deliv_agg(prev_start, prev_end, False)[3]
        ctx["delivery_stats"] = {
            "count": cnt,
            "fees": fees,
            "costs": costs,
            "net": net,
            "trend": trend(net, prev_net),
        }
        deliv_days = (
            db.query(DeliveryOrder.order_date, func.sum(DeliveryOrder.delivery_fee_collected - DeliveryOrder.courier_cost - DeliveryOrder.fuel_cost - DeliveryOrder.commission))
            .filter(DeliveryOrder.order_date >= since if since else True)
            .group_by(DeliveryOrder.order_date)
            .order_by(DeliveryOrder.order_date)
            .all()
        )
        ctx["delivery_chart"] = {"labels": [str(d) for d, _ in deliv_days], "data": [float(v) for _, v in deliv_days]}
        courier_map = {c.id: c for c in db.query(Courier).all()}
        recent_deliv = db.query(DeliveryOrder).order_by(DeliveryOrder.order_date.desc(), DeliveryOrder.id.desc()).limit(6).all()
        ctx["recent_deliv"] = [
            {
                "order": o,
                "courier": courier_map.get(o.courier_id),
                "net": o.delivery_fee_collected - o.courier_cost - o.fuel_cost - o.commission,
            }
            for o in recent_deliv
        ]

    # ---------- الأداء: آخر فترة ----------
    if user.has_permission("performance.view"):
        top = db.query(ProductSale).order_by(ProductSale.amount.desc()).limit(5).all()
        ctx["top_products"] = [
            {"name": p.product_name, "qty": p.quantity, "amount": p.amount} for p in top
        ]
        latest_period = db.query(Period).order_by(Period.start_date.desc(), Period.id.desc()).first()
        if latest_period:
            kpis = {e.key: e.value for e in db.query(KpiEntry).filter_by(period_id=latest_period.id).all()}
            ctx["period_card"] = {
                "name": latest_period.name,
                "sales": kpis.get("sales", 0),
                "net_profit": kpis.get("net_profit", 0),
                "order_count": kpis.get("order_count", 0),
            }

    # ---------- المخزون ----------
    if user.has_permission("inventory.view"):
        stock_value, stock_name = latest_stock_value(db)
        ctx["stock_value"] = stock_value
        ctx["stock_name"] = stock_name
        ctx["product_count"] = db.query(Product).count()

    # ---------- المستخدمون ----------
    if user.has_permission("users.manage"):
        ctx["user_count"] = db.query(User).count()

    return render(request, "dashboard.html", ctx)
