"""تسجيل الدخول والخروج."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User

router = APIRouter()


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db)):
    user_id = request.session.get("user_id")
    if user_id:
        user = db.get(User, user_id)
        if user and user.is_active:
            return RedirectResponse("/", status_code=303)
    user_count = db.query(User).count()
    ctx = {"error": "", "user_count": user_count}
    return render(request, "login.html", ctx)


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    error = ""
    user = db.query(User).filter(User.username == username.strip()).first()
    if user is None or not user.check_password(password):
        error = "اسم المستخدم أو كلمة المرور غير صحيحة"
    elif not user.is_active:
        error = "هذا الحساب موقوف، تواصل مع مدير النظام"
    else:
        request.session["user_id"] = user.id
        return RedirectResponse("/", status_code=303)
    ctx = {"error": error, "user_count": db.query(User).count()}
    return render(request, "login.html", ctx)


@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
