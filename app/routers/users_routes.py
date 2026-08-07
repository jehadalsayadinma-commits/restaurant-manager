"""إدارة المستخدمين والأدوار والصلاحيات."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..auth import PERMISSIONS, PERMISSION_KEYS
from ..context import make_context
from ..database import get_db
from ..models import Role, User
from .deps import require_permission

router = APIRouter()
manage = require_permission("users.manage")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request):
    return RedirectResponse(request.headers.get("referer", "/users"), status_code=303)


# ============================================================
#  المستخدمون
# ============================================================

@router.get("", response_class=HTMLResponse)
def users_page(request: Request, db: Session = Depends(get_db), user: User = Depends(manage)):
    users = db.query(User).order_by(User.id).all()
    roles = db.query(Role).order_by(Role.id).all()
    ctx = make_context(request, db, user, users=users, roles=roles)
    return render(request, "users.html", ctx)


@router.post("/create")
def create_user(
    request: Request,
    username: str = Form(...),
    full_name: str = Form(...),
    password: str = Form(...),
    role_id: int = Form(0),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    if db.query(User).filter(User.username == username.strip()).first():
        request.session["flash"] = "اسم المستخدم موجود مسبقاً"
        return redirect_back(request)
    user = User(username=username.strip(), full_name=full_name.strip())
    user.set_password(password)
    role = db.get(Role, role_id) if role_id else None
    user.role = role or db.query(Role).filter_by(name="مشاهد").first()
    db.add(user)
    db.commit()
    return redirect_back(request)


@router.post("/{user_id}/update")
def update_user(
    user_id: int,
    request: Request,
    full_name: str = Form(...),
    role_id: int = Form(0),
    is_active: bool = Form(False),
    db: Session = Depends(get_db),
    user: User = Depends(manage),
):
    target = db.get(User, user_id)
    if not target:
        return redirect_back(request)

    role = db.get(Role, role_id) if role_id else None
    if role:
        # منع قفل الحساب: لا يمكن لأي مستخدم تغيير دوره إلى دور بلا صلاحية إدارة
        # إذا كان هو آخر من يملك صلاحية الإدارة.
        new_can_manage = role.has_all or "users.manage" in (role.permissions or [])
        if not new_can_manage and target.has_permission("users.manage"):
            managers = [
                u for u in db.query(User).all()
                if u.is_active and u.id != target.id and u.has_permission("users.manage")
            ]
            if not managers:
                request.session["flash"] = "لا يمكن تغيير دور هذا المستخدم: لا يوجد مدير آخر"
                return redirect_back(request)
            if target.id == user.id:
                request.session["flash"] = "لا يمكنك تغيير دورك إلى دور بلا صلاحية إدارة"
                return redirect_back(request)

    target.full_name = full_name.strip()
    if not (is_active is False and target.id == user.id):
        target.is_active = is_active
    if role:
        target.role = role
    db.commit()
    return redirect_back(request)


@router.post("/{user_id}/password")
def reset_password(
    user_id: int,
    request: Request,
    password: str = Form(...),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    user = db.get(User, user_id)
    if user and password:
        user.set_password(password)
        db.commit()
    return redirect_back(request)


@router.post("/{user_id}/delete")
def delete_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(manage),
):
    target = db.get(User, user_id)
    if target and target.id != user.id:
        if target.has_permission("users.manage"):
            others = [
                u for u in db.query(User).all()
                if u.id != target.id and u.has_permission("users.manage")
            ]
            if not others:
                request.session["flash"] = "لا يمكن حذف آخر مستخدم بصلاحية الإدارة"
                return redirect_back(request)
        db.delete(target)
        db.commit()
    return redirect_back(request)


# ============================================================
#  الأدوار والصلاحيات
# ============================================================

@router.get("/roles", response_class=HTMLResponse)
def roles_page(request: Request, db: Session = Depends(get_db), user: User = Depends(manage)):
    roles = db.query(Role).order_by(Role.id).all()
    ctx = make_context(request, db, user,
                       roles=roles, permissions=PERMISSIONS, all_keys=PERMISSION_KEYS)
    return render(request, "roles.html", ctx)


@router.post("/roles/create")
def create_role(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    perms: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    if db.query(Role).filter(Role.name == name.strip()).first():
        return redirect_back(request)
    db.add(Role(name=name.strip(), description=description.strip(), permissions=list(perms)))
    db.commit()
    return redirect_back(request)


@router.post("/roles/{role_id}/update")
def update_role(
    role_id: int,
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    perms: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    role = db.get(Role, role_id)
    if role:
        role.name = name.strip()
        role.description = description.strip()
        role.permissions = list(perms)
        db.commit()
    return redirect_back(request)


@router.post("/roles/{role_id}/delete")
def delete_role(
    role_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(manage),
):
    role = db.get(Role, role_id)
    if role and not role.is_system and not role.users:
        db.delete(role)
        db.commit()
    return redirect_back(request)
