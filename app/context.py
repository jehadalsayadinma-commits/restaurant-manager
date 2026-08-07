"""أدوات مساعدة مشتركة للقوالب والسياق."""

from fastapi import Request
from sqlalchemy.orm import Session

from .config import PUBLIC_URL
from .models import Setting, User


def get_settings(db: Session) -> dict:
    rows = db.query(Setting).all()
    return {r.key: r.value for r in rows}


def get_setting(db: Session, key: str, default: str = "") -> str:
    row = db.get(Setting, key)
    return row.value if row else default


def save_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


def get_user_from_session(request: Request, db: Session) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    user = db.get(User, user_id)
    if user and not user.is_active:
        return None
    return user


def make_context(request: Request, db: Session, user: User | None, **extra) -> dict:
    settings = get_settings(db)
    ctx = {
        "request": request,
        "settings": settings,
        "user": user,
        "current_path": request.url.path,
        "public_url": PUBLIC_URL,
        "has_perm": (lambda p: user.has_permission(p)) if user else (lambda p: False),
    }
    ctx.update(extra)
    return ctx


def fmt_number(value, currency: str = "", digits: int = 2) -> str:
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return str(value)
    text = f"{v:,.{digits}f}"
    if text.endswith(".00"):
        text = text[:-3]
    elif text.endswith(".0"):
        text = text[:-2]
    return text


def fmt_money(value, currency: str = "ج.م") -> str:
    return f"{fmt_number(value, currency)} {currency}".strip()
