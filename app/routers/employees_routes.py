"""الوحدة 8: الموظفون والسلف — بيانات الموظفين وكشف السلف والخصومات.

- قائمة الموظفين مع ملخص (الراتب، إجمالي السلف، إجمالي الخصومات، الصافي).
- صفحة تفاصيل كل موظف: إضافة سلفة / خصم وحذفهما.
- تقرير كشف لكل موظف وتصدير إكسل/PDF.
"""

from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..context import get_settings, make_context
from ..database import get_db
from ..exports import excel_export, pdf_export
from ..models import Employee, EmployeeAdvance, EmployeeDeduction, User
from .deps import require_permission

router = APIRouter()

view = require_permission("employees.view")
edit = require_permission("employees.edit")
delete = require_permission("employees.delete")
reports_perm = require_permission("employees.reports")
export = require_permission("employees.export")


def render(request: Request, name: str, ctx: dict):
    from ..main import templates
    return templates.TemplateResponse(request, name, ctx)


def redirect_back(request: Request, default="/employees"):
    return RedirectResponse(request.headers.get("referer", default), status_code=303)


def as_float(value) -> float:
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0


def parse_date(value: str, default=None):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def currency_of(db: Session) -> str:
    return get_settings(db).get("currency", "ج.م")


def employee_summary(emp: Employee) -> dict:
    advances = sum(a.amount for a in emp.advances)
    deductions = sum(d.amount for d in emp.deductions)
    return {
        "advances": advances,
        "deductions": deductions,
        "net": emp.salary - advances - deductions,
    }


# ============================================================
#  قائمة الموظفين
# ============================================================

@router.get("", response_class=HTMLResponse)
def employees_list(request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    employees = db.query(Employee).order_by(Employee.name).all()
    rows = []
    for emp in employees:
        s = employee_summary(emp)
        rows.append({**{c.name: getattr(emp, c.name) for c in Employee.__table__.columns}, **s})
    ctx = make_context(
        request, db, user,
        employees=employees, rows=rows, currency=currency_of(db),
        today=date.today().isoformat(),
    )
    return render(request, "employees/list.html", ctx)


# ============================================================
#  حفظ / حذف موظف
# ============================================================

@router.get("/new", response_class=HTMLResponse)
def employee_new(request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    ctx = make_context(
        request, db, user,
        emp=None, today=date.today().isoformat(),
    )
    return render(request, "employees/form.html", ctx)


@router.get("/{employee_id}/edit", response_class=HTMLResponse)
def employee_edit(employee_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(edit)):
    emp = db.get(Employee, employee_id)
    if not emp:
        return RedirectResponse("/employees", status_code=303)
    ctx = make_context(
        request, db, user,
        emp=emp, today=date.today().isoformat(),
    )
    return render(request, "employees/form.html", ctx)


@router.post("/save")
def employee_save(
    request: Request,
    employee_id: int = Form(0),
    name: str = Form(...),
    phone: str = Form(""),
    job_title: str = Form(""),
    salary: str = Form("0"),
    hire_date: str = Form(""),
    notes: str = Form(""),
    is_active: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    name = name.strip()
    if not name:
        return redirect_back(request)
    emp = db.get(Employee, employee_id) if employee_id else None
    if not emp:
        emp = Employee(name=name)
        db.add(emp)
    emp.name = name
    emp.phone = phone.strip()
    emp.job_title = job_title.strip()
    emp.salary = as_float(salary)
    emp.hire_date = parse_date(hire_date)
    emp.notes = notes.strip()
    emp.is_active = (is_active == "1")
    db.commit()
    return RedirectResponse(f"/employees/{emp.id}", status_code=303)

@router.post("/{employee_id}/delete")
def employee_delete(employee_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    emp = db.get(Employee, employee_id)
    if emp:
        db.delete(emp)
        db.commit()
    return redirect_back(request, "/employees")


# ============================================================
#  تقرير الكشف + تصدير
# ============================================================

@router.get("/report", response_class=HTMLResponse)
def employees_report(request: Request, db: Session = Depends(get_db), user: User = Depends(reports_perm)):
    employees = db.query(Employee).order_by(Employee.name).all()
    rows = []
    for emp in employees:
        s = employee_summary(emp)
        rows.append({
            "name": emp.name,
            "job": emp.job_title or "—",
            "salary": emp.salary,
            "advances": s["advances"],
            "deductions": s["deductions"],
            "net": s["net"],
        })
    total_salary = sum(r["salary"] for r in rows)
    total_advances = sum(r["advances"] for r in rows)
    total_deductions = sum(r["deductions"] for r in rows)
    total_net = sum(r["net"] for r in rows)
    ctx = make_context(
        request, db, user,
        rows=rows, currency=currency_of(db),
        total_salary=total_salary, total_advances=total_advances,
        total_deductions=total_deductions, total_net=total_net,
        today_iso=date.today().isoformat(),
    )
    return render(request, "employees/report.html", ctx)


@router.get("/export")
def employees_export(
    request: Request,
    fmt: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(export),
):
    employees = db.query(Employee).order_by(Employee.name).all()
    columns = [
        ("t", "الاسم"), ("t", "الوظيفة"), ("r", "الراتب"),
        ("r", "السلف"), ("r", "الخصومات"), ("r", "الصافي المستحق"),
    ]
    rows = []
    for emp in employees:
        s = employee_summary(emp)
        rows.append([emp.name, emp.job_title or "", emp.salary, s["advances"], s["deductions"], s["net"]])

    title = "كشف الموظفين والسلف"
    name = f"employees_{date.today():%Y%m%d}.{fmt}"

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
#  تفاصيل موظف (سلف وخصومات)
# ============================================================

@router.get("/{employee_id}", response_class=HTMLResponse)
def employee_detail(employee_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(view)):
    emp = db.get(Employee, employee_id)
    if not emp:
        return RedirectResponse("/employees", status_code=303)
    advances = db.query(EmployeeAdvance).filter_by(employee_id=employee_id).order_by(EmployeeAdvance.advance_date.desc()).all()
    deductions = db.query(EmployeeDeduction).filter_by(employee_id=employee_id).order_by(EmployeeDeduction.deduction_date.desc()).all()
    summary = employee_summary(emp)
    ctx = make_context(
        request, db, user,
        emp=emp, advances=advances, deductions=deductions, summary=summary,
        currency=currency_of(db), today=date.today().isoformat(),
    )
    return render(request, "employees/detail.html", ctx)


# ============================================================
#  السلف
# ============================================================

@router.post("/{employee_id}/advances/save")
def advance_save(
    employee_id: int,
    request: Request,
    advance_id: int = Form(0),
    advance_date: str = Form(...),
    amount: str = Form("0"),
    notes: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    adv = db.get(EmployeeAdvance, advance_id) if advance_id else None
    if not adv:
        adv = EmployeeAdvance(employee_id=employee_id)
        db.add(adv)
    adv.advance_date = parse_date(advance_date, date.today())
    adv.amount = as_float(amount)
    adv.notes = notes.strip()
    db.commit()
    return redirect_back(request, f"/employees/{employee_id}")


@router.post("/advances/{advance_id}/delete")
def advance_delete(advance_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    adv = db.get(EmployeeAdvance, advance_id)
    if adv:
        emp_id = adv.employee_id
        db.delete(adv)
        db.commit()
        return redirect_back(request, f"/employees/{emp_id}")
    return redirect_back(request, "/employees")


# ============================================================
#  الخصومات
# ============================================================

@router.post("/{employee_id}/deductions/save")
def deduction_save(
    employee_id: int,
    request: Request,
    deduction_id: int = Form(0),
    deduction_date: str = Form(...),
    amount: str = Form("0"),
    reason: str = Form(""),
    db: Session = Depends(get_db),
    _: User = Depends(edit),
):
    ded = db.get(EmployeeDeduction, deduction_id) if deduction_id else None
    if not ded:
        ded = EmployeeDeduction(employee_id=employee_id)
        db.add(ded)
    ded.deduction_date = parse_date(deduction_date, date.today())
    ded.amount = as_float(amount)
    ded.reason = reason.strip()
    db.commit()
    return redirect_back(request, f"/employees/{employee_id}")


@router.post("/deductions/{deduction_id}/delete")
def deduction_delete(deduction_id: int, request: Request, db: Session = Depends(get_db), _: User = Depends(delete)):
    ded = db.get(EmployeeDeduction, deduction_id)
    if ded:
        emp_id = ded.employee_id
        db.delete(ded)
        db.commit()
        return redirect_back(request, f"/employees/{emp_id}")
    return redirect_back(request, "/employees")
