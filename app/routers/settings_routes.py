"""إعدادات النظام: الشركة، الشعار، العملة، المظهر."""

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import BASE_DIR
from ..context import get_settings, make_context, save_setting
from ..database import get_db
from ..models import User
from .deps import require_permission

router = APIRouter()
manage = require_permission("settings.manage")

LOGO_DIR = BASE_DIR / "app" / "static" / "img"
LOGO_PATH = LOGO_DIR / "company_logo.png"


class ThemeBody(BaseModel):
    theme: str


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/settings"):
    return RedirectResponse(request.headers.get("referer", default), status_code=303)


@router.get("", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db), user: User = Depends(manage)):
    ctx = make_context(request, db, user, settings_dict=get_settings(db))
    return render(request, "settings.html", ctx)


@router.post("/save")
def save_settings(
    request: Request,
    company_name: str = Form(""),
    company_tagline: str = Form(""),
    currency: str = Form("ج.م"),
    theme_default: str = Form("light"),
    footer_text: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    save_setting(db, "company_name", company_name.strip())
    save_setting(db, "company_tagline", company_tagline.strip())
    save_setting(db, "currency", currency.strip())
    save_setting(db, "theme_default", theme_default)
    save_setting(db, "footer_text", footer_text.strip())
    db.commit()
    return redirect_back(request)


@router.post("/logo")
async def upload_logo(
    request: Request,
    logo: UploadFile,
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    try:
        LOGO_DIR.mkdir(parents=True, exist_ok=True)
        with LOGO_PATH.open("wb") as f:
            shutil.copyfileobj(logo.file, f)
        save_setting(db, "company_logo", "/static/img/company_logo.png")
        db.commit()
    except Exception:
        pass
    return redirect_back(request)


@router.post("/logo/remove")
def remove_logo(request: Request, db: Session = Depends(get_db), _: User = Depends(manage)):
    save_setting(db, "company_logo", "")
    try:
        if LOGO_PATH.exists():
            LOGO_PATH.unlink()
    except Exception:
        pass
    db.commit()
    return redirect_back(request)


@router.post("/theme")
def set_theme(request: Request, body: ThemeBody, db: Session = Depends(get_db)):
    theme = body.theme
    user_id = request.session.get("user_id")
    if user_id:
        user = db.get(User, user_id)
        if user and theme in ("light", "dark"):
            user.theme = theme
            db.commit()
    return {"ok": True}
