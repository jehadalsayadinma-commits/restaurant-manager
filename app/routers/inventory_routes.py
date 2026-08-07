"""الوحدة 4: المنتجات والمكونات والمخزون والجرد.

- مكونات خام (أصناف مخزنية) بوحدة وتكلفة لكل وحدة.
- منتجات للبيع مع وصفة معيارية (مكوناتها وتكاليفها) + حساب هامش الربح.
- فترات جرد دورية: رصيد بداية/مشتريات/رصيد نهاية → الاستهلاك الفعلي وتكلفته.
- تصدير تقرير الجرد إكسل/PDF.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_export, pdf_export
from ..models import Ingredient, Period, Product, StockItem, StockPeriod, User
from .deps import require_permission

router = APIRouter()

view = require_permission("inventory.view")
edit = require_permission("inventory.edit")
delete = require_permission("inventory.delete")
reports_perm = require_permission("inventory.reports")
export = require_permission("inventory.export")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/inventory"):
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


def ingredient_map(db: Session) -> dict:
    return {i.id: i for i in db.query(Ingredient).all()}


def recipe_cost(product: Product, ing_map: dict) -> float:
    """تكلفة الوصفة = مجموع (كمية المكوّن × تكلفة الوحدة)."""
    total = 0.0
    for item in (product.recipe or []):
        ing = ing_map.get(item.get("ingredient_id"))
        if ing:
            total += as_float(item.get("qty")) * ing.cost_per_unit
    return round(total, 2)


# ============================================================
#  الصفحة الرئيسية للمخزون
# ============================================================

@router.get("", response_class=HTMLResponse)
def inventory_index(request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    ingredients = db.query(Ingredient).order_by(Ingredient.name).all()
    products = db.query(Product).order_by(Product.name).all()
    periods = db.query(StockPeriod).order_by(StockPeriod.start_date.desc(), StockPeriod.id.desc()).all()
    ing_map = ingredient_map(db)

    latest = periods[0] if periods else None
    latest_items = latest.items if latest else []
    latest_cost = 0.0
    consumed_rows = []
    for it in latest_items:
        ing = ing_map.get(it.ingredient_id)
        unit_cost = ing.cost_per_unit if ing else 0
        latest_cost += it.closing_qty * unit_cost
        consumed_rows.append({
            "name": it.ingredient_name,
            "unit": ing.unit if ing else "",
            "opening": it.opening_qty,
            "purchases": it.purchases_qty,
            "closing": it.closing_qty,
            "consumed": it.consumed,
            "consumed_cost": round(it.consumed * unit_cost, 2),
        })

    product_rows = []
    for p in products:
        cost = recipe_cost(p, ing_map)
        margin = (p.sell_price - cost) if p.sell_price else 0
        margin_pct = (margin / p.sell_price * 100) if p.sell_price else 0
        product_rows.append({"product": p, "cost": cost, "margin": margin, "margin_pct": margin_pct})

    stats = {
        "ingredients": len(ingredients),
        "products": len(products),
        "periods": len(periods),
        "stock_value": latest_cost,
    }
    ctx = make_context(
        request, db, user,
        stats=stats,
        ingredients=ingredients,
        product_rows=product_rows,
        latest=latest,
        consumed_rows=consumed_rows,
        currency=currency_of(db),
    )
    return render(request, "inventory/index.html", ctx)


# ============================================================
#  المكونات الخام
# ============================================================

@router.get("/ingredients", response_class=HTMLResponse)
def ingredients_manage(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    ingredients = db.query(Ingredient).order_by(Ingredient.name).all()
    ctx = make_context(request, db, user, ingredients=ingredients)
    return render(request, "inventory/ingredients.html", ctx)


@router.post("/ingredients/save")
def ingredient_save(
    request: Request,
    ingredient_id: int = Form(0),
    name: str = Form(...),
    unit: str = Form(""),
    cost_per_unit: str = Form("0"),
    category: str = Form(""),
    is_active: str = Form("1"),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request, "/inventory/ingredients")
    ing = db.get(Ingredient, ingredient_id) if ingredient_id else None
    if not ing:
        existing = db.query(Ingredient).filter(Ingredient.name == name).first()
        if existing:
            return redirect_back(request, "/inventory/ingredients")
        ing = Ingredient(name=name)
        db.add(ing)
    ing.name = name
    ing.unit = unit.strip()
    ing.cost_per_unit = as_float(cost_per_unit)
    ing.category = category.strip()
    ing.is_active = (is_active == "1")
    db.commit()
    return redirect_back(request, "/inventory/ingredients")


@router.post("/ingredients/{ingredient_id}/delete")
def ingredient_delete(ingredient_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    ing = db.get(Ingredient, ingredient_id)
    if ing:
        db.delete(ing)
        db.commit()
    return redirect_back(request, "/inventory/ingredients")


# ============================================================
#  المنتجات والوصفات
# ============================================================

@router.get("/products", response_class=HTMLResponse)
def products_manage(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    ingredients = db.query(Ingredient).filter(Ingredient.is_active == True).order_by(Ingredient.name).all()  # noqa: E712
    products = db.query(Product).order_by(Product.name).all()
    ing_map = ingredient_map(db)
    product_rows = []
    for p in products:
        cost = recipe_cost(p, ing_map)
        margin = (p.sell_price - cost) if p.sell_price else 0
        margin_pct = (margin / p.sell_price * 100) if p.sell_price else 0
        product_rows.append({"product": p, "cost": cost, "margin": margin, "margin_pct": margin_pct})
    ctx = make_context(
        request, db, user,
        ingredients=ingredients, product_rows=product_rows, ing_map=ing_map,
        currency=currency_of(db),
    )
    return render(request, "inventory/products.html", ctx)


@router.post("/products/save")
def product_save(
    request: Request,
    product_id: int = Form(0),
    name: str = Form(...),
    category: str = Form(""),
    sell_price: str = Form("0"),
    is_active: str = Form("1"),
    recipe_ingredient: list[str] = Form(default=[]),
    recipe_qty: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request, "/inventory/products")
    prod = db.get(Product, product_id) if product_id else None
    if not prod:
        existing = db.query(Product).filter(Product.name == name).first()
        if existing:
            return redirect_back(request, "/inventory/products")
        prod = Product(name=name)
        db.add(prod)

    recipe = []
    for i, rid in enumerate(recipe_ingredient):
        rid = (rid or "").strip()
        if not rid or not rid.isdigit():
            continue
        qty = as_float(recipe_qty[i] if i < len(recipe_qty) else 0)
        if qty > 0:
            recipe.append({"ingredient_id": int(rid), "qty": qty})

    prod.name = name
    prod.category = category.strip()
    prod.sell_price = as_float(sell_price)
    prod.is_active = (is_active == "1")
    prod.recipe = recipe
    db.commit()
    return redirect_back(request, "/inventory/products")


@router.post("/products/{product_id}/delete")
def product_delete(product_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    prod = db.get(Product, product_id)
    if prod:
        db.delete(prod)
        db.commit()
    return redirect_back(request, "/inventory/products")


# ============================================================
#  فترات الجرد
# ============================================================

@router.get("/stock", response_class=HTMLResponse)
def stock_list(request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    periods = db.query(StockPeriod).order_by(StockPeriod.start_date.desc(), StockPeriod.id.desc()).all()
    rows = []
    for p in periods:
        total_opening = sum(it.opening_qty for it in p.items)
        total_purchases = sum(it.purchases_qty for it in p.items)
        total_closing = sum(it.closing_qty for it in p.items)
        total_consumed = sum(it.consumed for it in p.items)
        rows.append({
            "period": p,
            "count": len(p.items),
            "opening": total_opening,
            "purchases": total_purchases,
            "closing": total_closing,
            "consumed": total_consumed,
        })
    ctx = make_context(request, db, user, rows=rows)
    return render(request, "inventory/stock.html", ctx)


@router.get("/stock/new", response_class=HTMLResponse)
def stock_new(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    last = db.query(StockPeriod).order_by(StockPeriod.start_date.desc(), StockPeriod.id.desc()).first()
    ctx = make_context(
        request, db, user,
        today=date.today().isoformat(),
        default_end=(date.today() + timedelta(days=30)).isoformat(),
        copy_from=last.id if last else 0,
    )
    return render(request, "inventory/stock_form.html", ctx)


@router.post("/stock/create")
def stock_create(
    request: Request,
    name: str = Form(...),
    start_date: str = Form(...),
    end_date: str = Form(...),
    notes: str = Form(""),
    copy_from: int = Form(0),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request, "/inventory/stock")
    period = StockPeriod(
        name=name,
        start_date=parse_date(start_date, date.today()),
        end_date=parse_date(end_date, date.today()),
        notes=notes.strip(),
    )
    db.add(period)
    db.flush()

    ingredients = db.query(Ingredient).order_by(Ingredient.name).all()
    prev_items: dict = {}
    if copy_from:
        prev = db.get(StockPeriod, copy_from)
        if prev:
            prev_items = {it.ingredient_id: it.closing_qty for it in prev.items}

    for ing in ingredients:
        # رصيد البداية = رصيد نهاية آخر فترة إن وُجد
        opening = prev_items.get(ing.id, 0)
        db.add(StockItem(
            stock_period_id=period.id,
            ingredient_id=ing.id,
            ingredient_name=ing.name,
            opening_qty=opening,
            purchases_qty=0,
            purchases_value=0,
            closing_qty=opening,
        ))
    db.commit()
    return RedirectResponse(f"/inventory/stock/{period.id}", status_code=303)


@router.get("/stock/{period_id}", response_class=HTMLResponse)
def stock_detail(period_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    period = db.get(StockPeriod, period_id)
    if not period:
        return RedirectResponse("/inventory/stock", status_code=303)
    ing_map = ingredient_map(db)
    items = period.items
    item_rows = []
    total_cost = 0.0
    for it in items:
        ing = ing_map.get(it.ingredient_id)
        unit_cost = ing.cost_per_unit if ing else 0
        consumed = it.consumed
        total_cost += consumed * unit_cost
        item_rows.append({
            "item": it,
            "unit": ing.unit if ing else "",
            "cost": unit_cost,
            "consumed": consumed,
            "consumed_cost": round(consumed * unit_cost, 2),
        })
    item_rows.sort(key=lambda r: r["item"].ingredient_name)

    # مكونات غير مضافة بعد (لإضافة صنف للجرد)
    added_ids = {it.ingredient_id for it in items}
    available = [i for i in db.query(Ingredient).all() if i.id not in added_ids]

    ctx = make_context(
        request, db, user,
        period=period, item_rows=item_rows, available=available,
        total_cost=round(total_cost, 2),
        currency=currency_of(db),
    )
    return render(request, "inventory/stock_detail.html", ctx)


@router.post("/stock/{period_id}/save")
def stock_save(
    period_id: int,
    request: Request,
    item_id: list[str] = Form(default=[]),
    opening_qty: list[str] = Form(default=[]),
    purchases_qty: list[str] = Form(default=[]),
    purchases_value: list[str] = Form(default=[]),
    closing_qty: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(StockPeriod, period_id)
    if not period:
        return RedirectResponse("/inventory/stock", status_code=303)
    items = {str(it.id): it for it in period.items}
    for i, sid in enumerate(item_id):
        it = items.get(sid)
        if not it:
            continue
        it.opening_qty = as_float(opening_qty[i] if i < len(opening_qty) else 0)
        it.purchases_qty = as_float(purchases_qty[i] if i < len(purchases_qty) else 0)
        it.purchases_value = as_float(purchases_value[i] if i < len(purchases_value) else 0)
        it.closing_qty = as_float(closing_qty[i] if i < len(closing_qty) else 0)
    db.commit()
    return RedirectResponse(f"/inventory/stock/{period_id}", status_code=303)


@router.post("/stock/{period_id}/add-item")
def stock_add_item(
    period_id: int,
    request: Request,
    ingredient_id: int = Form(...),
    opening_qty: str = Form("0"),
    purchases_qty: str = Form("0"),
    purchases_value: str = Form("0"),
    closing_qty: str = Form("0"),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    period = db.get(StockPeriod, period_id)
    if not period:
        return RedirectResponse("/inventory/stock", status_code=303)
    ing = db.get(Ingredient, ingredient_id)
    if ing:
        exists = db.query(StockItem).filter_by(stock_period_id=period.id, ingredient_id=ing.id).first()
        if not exists:
            db.add(StockItem(
                stock_period_id=period.id,
                ingredient_id=ing.id,
                ingredient_name=ing.name,
                opening_qty=as_float(opening_qty),
                purchases_qty=as_float(purchases_qty),
                purchases_value=as_float(purchases_value),
                closing_qty=as_float(closing_qty),
            ))
            db.commit()
    return RedirectResponse(f"/inventory/stock/{period_id}", status_code=303)


@router.post("/stock/{period_id}/delete")
def stock_delete(period_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    period = db.get(StockPeriod, period_id)
    if period:
        db.delete(period)
        db.commit()
    return RedirectResponse("/inventory/stock", status_code=303)


# ============================================================
#  تحليل استهلاك المخزون (فعلي مقابل الوصفات)
# ============================================================

@router.get("/consumption", response_class=HTMLResponse)
def consumption_analysis(
    request: Request,
    stock_id: str = "",
    sales_period_id: str = "",
    db: Session = Depends(get_db),
    user: User = Depends(reports_perm),
):
    stocks = db.query(StockPeriod).order_by(StockPeriod.start_date.desc(), StockPeriod.id.desc()).all()
    sales_periods = db.query(Period).order_by(Period.start_date.desc(), Period.id.desc()).all()

    stock = None
    if stock_id and stock_id.isdigit():
        stock = db.get(StockPeriod, int(stock_id))
    if not stock:
        stock = stocks[0] if stocks else None

    sales_period = None
    if sales_period_id and sales_period_id.isdigit():
        sales_period = db.get(Period, int(sales_period_id))
    if not sales_period:
        sales_period = sales_periods[0] if sales_periods else None

    if not stock:
        ctx = make_context(
            request, db, user,
            stocks=stocks, sales_periods=sales_periods, stock=None, sales_period=None,
            empty=True,
        )
        return render(request, "inventory/consumption.html", ctx)

    ing_map = ingredient_map(db)
    products = {p.name: p for p in db.query(Product).all()}

    # الاستهلاك المتوقع من مبيعات الفترة المختارة
    expected: dict = {}
    expected_cost = 0.0
    matched_products = 0
    if sales_period:
        for sale in sales_period.product_sales:
            prod = products.get(sale.product_name)
            if not prod or not prod.recipe:
                continue
            matched_products += 1
            for item in prod.recipe:
                ing_id = item.get("ingredient_id")
                qty = as_float(item.get("qty")) * sale.quantity
                expected[ing_id] = expected.get(ing_id, 0.0) + qty
        expected_cost = sum(
            v * (ing_map.get(k).cost_per_unit if ing_map.get(k) else 0)
            for k, v in expected.items()
        )

    # مقارنة بالاستهلاك الفعلي من الجرد
    rows = []
    actual_cost = 0.0
    for it in stock.items:
        name = it.ingredient_name
        unit_cost = ing_map[it.ingredient_id].cost_per_unit if ing_map.get(it.ingredient_id) else 0
        actual = it.consumed
        exp = expected.get(it.ingredient_id, 0.0)
        diff = actual - exp
        variance_pct = (diff / exp * 100) if exp else None
        actual_cost += actual * unit_cost

        if exp and (abs(variance_pct or 0) >= 15 or abs(diff) >= 0.5):
            status = "high" if diff > 0 else "low"
        elif exp:
            status = "ok"
        else:
            status = "unknown"

        if status == "high":
            recommendation = "استهلاك أعلى من المتوقع — راجع الجرد والتالف والهدر وسجّلها تسوية خصم"
        elif status == "low":
            recommendation = "استهلاك أقل من المتوقع — راجع الوصفة أو بيانات الجرد"
        elif status == "ok":
            recommendation = "مطابق للوصفات ضمن الحدود المسموحة"
        else:
            recommendation = "لا توجد مبيعات مطابقة للوصفات لحساب المتوقع"

        rows.append({
            "name": name, "unit": ing_map[it.ingredient_id].unit if ing_map.get(it.ingredient_id) else "",
            "unit_cost": unit_cost,
            "actual": actual, "expected": exp, "diff": diff,
            "variance_pct": variance_pct, "status": status,
            "recommendation": recommendation,
            "actual_cost": round(actual * unit_cost, 2),
        })
    rows.sort(key=lambda r: -abs(r["diff"]) if r["diff"] else 0)

    flags = [r for r in rows if r["status"] in ("high", "low")]
    diff_value = round(actual_cost - expected_cost, 2)

    ctx = make_context(
        request, db, user,
        stocks=stocks, sales_periods=sales_periods,
        stock=stock, sales_period=sales_period, empty=False,
        rows=rows, flags=flags,
        actual_cost=round(actual_cost, 2), expected_cost=round(expected_cost, 2),
        diff_value=diff_value, matched_products=matched_products,
        currency=currency_of(db),
    )
    return render(request, "inventory/consumption.html", ctx)


@router.get("/consumption/export")
def consumption_export(
    request: Request,
    stock_id: str = "",
    sales_period_id: str = "",
    fmt: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    stock = db.get(StockPeriod, int(stock_id)) if stock_id and stock_id.isdigit() else None
    if not stock:
        return RedirectResponse("/inventory/consumption", status_code=303)
    sales_period = db.get(Period, int(sales_period_id)) if sales_period_id and sales_period_id.isdigit() else None

    ing_map = ingredient_map(db)
    products = {p.name: p for p in db.query(Product).all()}
    expected: dict = {}
    if sales_period:
        for sale in sales_period.product_sales:
            prod = products.get(sale.product_name)
            if not prod or not prod.recipe:
                continue
            for item in prod.recipe:
                ing_id = item.get("ingredient_id")
                expected[ing_id] = expected.get(ing_id, 0.0) + as_float(item.get("qty")) * sale.quantity

    columns = [
        ("t", "الصنف"), ("r", "الاستهلاك الفعلي"), ("r", "المتوقع من الوصفات"),
        ("r", "الفرق"), ("r", "نسبة الانحراف %"), ("t", "الحالة"), ("t", "التوصية"),
    ]
    rows = []
    for it in stock.items:
        actual = it.consumed
        exp = expected.get(it.ingredient_id, 0.0)
        diff = actual - exp
        variance_pct = round(diff / exp * 100, 1) if exp else ""
        if exp and (abs(variance_pct or 0) >= 15 or abs(diff) >= 0.5):
            status = "انحراف أعلى" if diff > 0 else "انحراف أقل"
        elif exp:
            status = "مطابق"
        else:
            status = "بدون مقارنة"
        rows.append([
            it.ingredient_name, actual, round(exp, 3), round(diff, 3),
            variance_pct, status, "مراجعة الجرد" if status == "انحراف أعلى" else "مراجعة الوصفة" if status == "انحراف أقل" else "—",
        ])

    title = f"تحليل استهلاك المخزون: {stock.name}"
    name = f"consumption_{stock.id}.{fmt}"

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


# ============================================================
#  تصدير تقرير الجرد
# ============================================================

@router.get("/stock/{period_id}/export")
def stock_export(
    period_id: int,
    request: Request,
    fmt: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    period = db.get(StockPeriod, period_id)
    if not period:
        return RedirectResponse("/inventory/stock", status_code=303)
    ing_map = ingredient_map(db)

    columns = [
        ("t", "الصنف"), ("t", "الوحدة"), ("r", "تكلفة الوحدة"),
        ("r", "رصيد البداية"), ("r", "المشتريات"), ("r", "رصيد النهاية"),
        ("r", "الاستهلاك"), ("r", "قيمة الاستهلاك"),
    ]
    rows = []
    for it in period.items:
        ing = ing_map.get(it.ingredient_id)
        unit_cost = ing.cost_per_unit if ing else 0
        rows.append([
            it.ingredient_name, ing.unit if ing else "", unit_cost,
            it.opening_qty, it.purchases_qty, it.closing_qty,
            it.consumed, round(it.consumed * unit_cost, 2),
        ])

    title = f"تقرير الجرد: {period.name}"
    name = f"inventory_{period.id}.{fmt}"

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
