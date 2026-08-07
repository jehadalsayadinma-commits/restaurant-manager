"""تبعيات الحماية — الصلاحيات على المسارات."""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User

LOGIN_URL = "/login"


class RedirectTo(Exception):
    """استثناء خاص لإعادة التوجيه بشكل نظيف."""

    def __init__(self, url: str, status_code: int = 303):
        self.url = url
        self.status_code = status_code


def require_login(request: Request, db: Session = Depends(get_db)) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise RedirectTo(LOGIN_URL)
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise RedirectTo(LOGIN_URL)
    return user


def require_permission(permission: str):
    """ينشئ تبعية تمنع الوصول إلا لحامل الصلاحية."""

    def checker(request: Request, db: Session = Depends(get_db), user: User = Depends(require_login)) -> User:
        if not user.has_permission(permission):
            raise RedirectTo("/?denied=1")
        return user

    return checker
