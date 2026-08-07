"""نقطة دخول التطبيق — إعداد FastAPI والقوالب والمسارات."""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.responses import RedirectResponse

from .config import BASE_DIR, PUBLIC_URL, SECRET_KEY, SESSION_HTTPS_ONLY
from .context import fmt_money, fmt_number
from .database import Base, SessionLocal, engine
from .routers import (
    auth_routes,
    cashier_routes,
    dashboard_routes,
    delivery_routes,
    employees_routes,
    finance_routes,
    inventory_routes,
    masterdata_routes,
    orders_routes,
    performance_routes,
    reports_routes,
    returns_routes,
    settings_routes,
    users_routes,
)
from .routers.deps import RedirectTo
from .seed import seed_all


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_all()
    yield


app = FastAPI(title="نظام إدارة المطاعم", lifespan=lifespan)


@app.exception_handler(RedirectTo)
async def redirect_to_handler(request: Request, exc: RedirectTo):
    return RedirectResponse(exc.url, status_code=exc.status_code)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")

templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))
templates.env.filters["fmt"] = fmt_number
templates.env.filters["money"] = fmt_money


# ============================================================
#  ملفات PWA (من الجذر لتغطية كل الموقع)
# ============================================================

@app.get("/sw.js", include_in_schema=False)
async def service_worker():
    return FileResponse(str(BASE_DIR / "app" / "static" / "sw.js"), media_type="application/javascript")


@app.get("/manifest.json", include_in_schema=False)
async def pwa_manifest():
    return FileResponse(str(BASE_DIR / "app" / "static" / "manifest.json"), media_type="application/manifest+json")


@app.get("/icon-{size}.png", include_in_schema=False)
async def pwa_icon(size: int):
    return FileResponse(str(BASE_DIR / "app" / "static" / f"icon-{size}.png"), media_type="image/png")


# ============================================================
#  أدوات محركات البحث (Google)
# ============================================================

@app.get("/robots.txt", include_in_schema=False, response_class=PlainTextResponse)
async def robots():
    sitemap = f"\nSitemap: {PUBLIC_URL}/sitemap.xml" if PUBLIC_URL else ""
    return PlainTextResponse("User-agent: *\nAllow: /" + sitemap)


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap():
    if not PUBLIC_URL:
        return Response(status_code=404)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{PUBLIC_URL}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>\n"
        f"  <url><loc>{PUBLIC_URL}/login</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>\n"
        "</urlset>"
    )
    return Response(content=xml, media_type="application/xml")


@app.middleware("http")
async def inject_company(request: Request, call_next):
    """حقن بيانات الشركة (الاسم والشعار) ورسائل التنبيه في القوالب في كل طلب."""
    request.state.company_name = ""
    request.state.company_logo = ""
    request.state.flash = ""
    try:
        request.state.flash = request.session.pop("flash", "")
        from .models import Setting

        db = SessionLocal()
        try:
            name = db.get(Setting, "company_name")
            logo = db.get(Setting, "company_logo")
            request.state.company_name = name.value if name else "مطعمي"
            request.state.company_logo = logo.value if logo else ""
        finally:
            db.close()
    except Exception:
        pass
    return await call_next(request)


# يجب تسجيل SessionMiddleware أخيراً حتى يكون الأبعد في تنفيذ الوسطاء،
# لأن inject_company يقرأ request.session.
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    same_site="lax",
    https_only=SESSION_HTTPS_ONLY,
)


# ============================================================
#  تسجيل المسارات
# ============================================================

app.include_router(auth_routes.router)
app.include_router(dashboard_routes.router)
app.include_router(users_routes.router, prefix="/users")
app.include_router(settings_routes.router, prefix="/settings")
app.include_router(masterdata_routes.router, prefix="/data")
app.include_router(cashier_routes.router, prefix="/cashier")
app.include_router(performance_routes.router, prefix="/performance")
app.include_router(orders_routes.router, prefix="/orders")
app.include_router(inventory_routes.router, prefix="/inventory")
app.include_router(delivery_routes.router, prefix="/delivery")
app.include_router(returns_routes.router, prefix="/returns")
app.include_router(employees_routes.router, prefix="/employees")
app.include_router(finance_routes.router, prefix="/finance")
app.include_router(reports_routes.router, prefix="/reports")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
