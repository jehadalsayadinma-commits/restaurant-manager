"""نموذج قاعدة البيانات — جميع وحدات النظام."""

from __future__ import annotations

import json
from datetime import date, datetime

import bcrypt
from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


# ============================================================
#  المستخدمون والصلاحيات
# ============================================================

class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    # قائمة مفاتيح الصلاحيات (JSON) — "all" تعني كل الصلاحيات
    permissions: Mapped[list] = mapped_column(JSON, default=list)

    users: Mapped[list["User"]] = relationship("User", back_populates="role")

    @property
    def has_all(self) -> bool:
        return bool(self.permissions) and "all" in self.permissions


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role_id: Mapped[int | None] = mapped_column(ForeignKey("roles.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    theme: Mapped[str] = mapped_column(String(10), default="light")  # light / dark
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    role: Mapped[Role | None] = relationship("Role", back_populates="users")

    def set_password(self, password: str) -> None:
        self.password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    def check_password(self, password: str) -> bool:
        try:
            return bcrypt.checkpw(password.encode("utf-8"), self.password_hash.encode("utf-8"))
        except ValueError:
            return False

    def has_permission(self, permission: str) -> bool:
        if not self.role:
            return False
        perms = self.role.permissions or []
        return "all" in perms or permission in perms


# ============================================================
#  إعدادات النظام (مفتاح / قيمة)
# ============================================================

class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")

    def as_bool(self) -> bool:
        return self.value.strip().lower() in ("1", "true", "yes", "نعم")


# ============================================================
#  الوحدة 1: الكاشير اليومي
# ============================================================

class Cashier(Base):
    __tablename__ = "cashiers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    days: Mapped[list["CashierDay"]] = relationship("CashierDay", back_populates="cashier")


class CashierDay(Base):
    """سجل يومي لكل كاشير."""

    __tablename__ = "cashier_days"

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    cashier_id: Mapped[int | None] = mapped_column(ForeignKey("cashiers.id"), nullable=True)
    cashier_name: Mapped[str] = mapped_column(String(120), default="")  # اسم حر إن لم يُختر من القائمة
    # المبيعات
    cash: Mapped[float] = mapped_column(Float, default=0)            # كاش
    network: Mapped[float] = mapped_column(Float, default=0)         # شبكة / بطاقة
    keta: Mapped[float] = mapped_column(Float, default=0)            # كيتا
    system_sales: Mapped[float] = mapped_column(Float, default=0)    # مبيعات النظام
    # المرتجعات
    returns: Mapped[float] = mapped_column(Float, default=0)
    # الفرق بين ما في الخزنة وما يجب أن يكون (قيمة موجبة زيادة / سالبة عجز)
    shortage_excess: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    cashier: Mapped[Cashier | None] = relationship("Cashier", back_populates="days")

    @property
    def name_display(self) -> str:
        return self.cashier.name if self.cashier else self.cashier_name

    @property
    def total(self) -> float:
        return self.cash + self.network + self.keta


# ============================================================
#  الوحدة 2: تقارير الأداء والفترات
#  التصميم مرن: المؤشرات تُحفظ كمفتاح/قيمة لكل فترة،
#  لذلك يمكن إضافة أي مؤشر جديد دون تعديل البرنامج.
# ============================================================

class Period(Base):
    __tablename__ = "periods"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    kpis: Mapped[list["KpiEntry"]] = relationship("KpiEntry", cascade="all, delete-orphan", back_populates="period")
    expenses: Mapped[list["Expense"]] = relationship("Expense", cascade="all, delete-orphan", back_populates="period")
    product_sales: Mapped[list["ProductSale"]] = relationship("ProductSale", cascade="all, delete-orphan", back_populates="period")


class KpiEntry(Base):
    """مؤشر أداء لفترة معينة (مفتاح/قيمة)."""

    __tablename__ = "kpi_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"), index=True)
    key: Mapped[str] = mapped_column(String(120), index=True)
    label: Mapped[str] = mapped_column(String(200), default="")
    value: Mapped[float] = mapped_column(Float, default=0)

    period: Mapped[Period] = relationship("Period", back_populates="kpis")


class Expense(Base):
    """بند مصروف تشغيلي (للتحليل والتكرار)."""

    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"), index=True)
    category: Mapped[str] = mapped_column(String(120), index=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    amount: Mapped[float] = mapped_column(Float, default=0)
    expense_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    period: Mapped[Period] = relationship("Period", back_populates="expenses")


class ProductSale(Base):
    """مبيعات المنتجات داخل فترة (لتحليل الأكثر والأقل مبيعاً)."""

    __tablename__ = "product_sales"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"), index=True)
    product_name: Mapped[str] = mapped_column(String(200), index=True)
    quantity: Mapped[float] = mapped_column(Float, default=0)
    amount: Mapped[float] = mapped_column(Float, default=0)

    period: Mapped[Period] = relationship("Period", back_populates="product_sales")


# ============================================================
#  الوحدة 3: مقارنة الطلبات (كيتا مقابل النظام)
# ============================================================

class OrderSource(Base):
    __tablename__ = "order_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    is_delivery_app: Mapped[bool] = mapped_column(Boolean, default=False)
    default_commission_pct: Mapped[float] = mapped_column(Float, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(120), index=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("order_sources.id"))
    order_date: Mapped[date] = mapped_column(Date, index=True)
    # قائمة العناصر: [{"name": "..", "qty": 1, "price": 50}]
    items: Mapped[list] = mapped_column(JSON, default=list)
    subtotal: Mapped[float] = mapped_column(Float, default=0)
    discount: Mapped[float] = mapped_column(Float, default=0)
    commission: Mapped[float] = mapped_column(Float, default=0)
    delivery_fee: Mapped[float] = mapped_column(Float, default=0)
    total: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    source: Mapped[OrderSource] = relationship("OrderSource")


# ============================================================
#  الوحدة 4: المنتجات والمكونات والمخزون والجرد
# ============================================================

class Ingredient(Base):
    """مكوّن خام (صنف مخزني)."""

    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    unit: Mapped[str] = mapped_column(String(30), default="")        # كجم / لتر / قطعة
    cost_per_unit: Mapped[float] = mapped_column(Float, default=0)
    category: Mapped[str] = mapped_column(String(120), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Product(Base):
    """منتج للبيع مع وصفته المعيارية (المكونات)."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    category: Mapped[str] = mapped_column(String(120), default="")
    sell_price: Mapped[float] = mapped_column(Float, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # الوصفة: [{"ingredient_id": 1, "qty": 0.2}, ...]
    recipe: Mapped[list] = mapped_column(JSON, default=list)


class StockPeriod(Base):
    """فترة جرد (بداية ونهاية فترة)."""

    __tablename__ = "stock_periods"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    items: Mapped[list["StockItem"]] = relationship("StockItem", cascade="all, delete-orphan", back_populates="period")


class StockItem(Base):
    """بند جرد لصنف داخل فترة."""

    __tablename__ = "stock_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    stock_period_id: Mapped[int] = mapped_column(ForeignKey("stock_periods.id"), index=True)
    ingredient_id: Mapped[int | None] = mapped_column(ForeignKey("ingredients.id"), nullable=True)
    ingredient_name: Mapped[str] = mapped_column(String(200))
    opening_qty: Mapped[float] = mapped_column(Float, default=0)
    purchases_qty: Mapped[float] = mapped_column(Float, default=0)
    purchases_value: Mapped[float] = mapped_column(Float, default=0)
    closing_qty: Mapped[float] = mapped_column(Float, default=0)

    period: Mapped[StockPeriod] = relationship("StockPeriod", back_populates="items")

    @property
    def consumed(self) -> float:
        """الاستهلاك الفعلي = بداية + مشتريات - نهاية"""
        return self.opening_qty + self.purchases_qty - self.closing_qty


# ============================================================
#  الوحدة 5: التوصيل والمندوبين
# ============================================================

class DeliveryCompany(Base):
    """شركة توصيل أو تطبيق طلبات."""

    __tablename__ = "delivery_companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    commission_pct: Mapped[float] = mapped_column(Float, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Courier(Base):
    """مندوب توصيل."""

    __tablename__ = "couriers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(30), default="")
    vehicle: Mapped[str] = mapped_column(String(50), default="")  # موتوسيكل / عربية
    base_salary: Mapped[float] = mapped_column(Float, default=0)
    hire_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")


class DeliveryOrder(Base):
    """طلب توصيل."""

    __tablename__ = "delivery_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(120), index=True)
    order_date: Mapped[date] = mapped_column(Date, index=True)
    courier_id: Mapped[int | None] = mapped_column(ForeignKey("couriers.id"), nullable=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("delivery_companies.id"), nullable=True)
    zone: Mapped[str] = mapped_column(String(120), default="")
    distance_km: Mapped[float] = mapped_column(Float, default=0)
    items_total: Mapped[float] = mapped_column(Float, default=0)      # قيمة الطلب
    commission: Mapped[float] = mapped_column(Float, default=0)       # عمولة التطبيق
    delivery_fee_collected: Mapped[float] = mapped_column(Float, default=0)
    courier_cost: Mapped[float] = mapped_column(Float, default=0)     # أجر المندوب لهذا الطلب
    fuel_cost: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(30), default="تم")     # تم / مرتجع / ملغي
    notes: Mapped[str] = mapped_column(Text, default="")

    courier: Mapped[Courier | None] = relationship("Courier")
    company: Mapped[DeliveryCompany | None] = relationship("DeliveryCompany")


class CourierSettlement(Base):
    """تسوية يومية مع مندوب (المحاسبة والتسليم اليومي)."""

    __tablename__ = "courier_settlements"

    id: Mapped[int] = mapped_column(primary_key=True)
    courier_id: Mapped[int] = mapped_column(ForeignKey("couriers.id"))
    settle_date: Mapped[date] = mapped_column(Date, index=True)
    trips: Mapped[int] = mapped_column(default=0)
    cash_received: Mapped[float] = mapped_column(Float, default=0)    # ما استلمه من العملاء
    cash_turned_in: Mapped[float] = mapped_column(Float, default=0)   # ما سلّمه
    bonuses: Mapped[float] = mapped_column(Float, default=0)
    deductions: Mapped[float] = mapped_column(Float, default=0)
    shortage_excess: Mapped[float] = mapped_column(Float, default=0)  # عجز/زيادة
    notes: Mapped[str] = mapped_column(Text, default="")

    courier: Mapped[Courier] = relationship("Courier")

    @property
    def name_display(self) -> str:
        return self.courier.name


def parse_json(value: str, default=None):
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default if default is not None else []


# ============================================================
#  الوحدة 6: المرتجعات
# ============================================================

class ReturnEntry(Base):
    """مرتجع: كاشير + قيمة + أصناف + سبب + تاريخ.

    reason_clarified: هل سبب الإرجاع موضح أم لا
    attachment_provided: هل المرتجع مرفق (السلعة أُعيدت فعلياً)
    items: [{"name": "..", "qty": 1, "price": 50}]
    """

    __tablename__ = "return_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    return_date: Mapped[date] = mapped_column(Date, index=True)
    cashier_id: Mapped[int | None] = mapped_column(ForeignKey("cashiers.id"), nullable=True)
    cashier_name: Mapped[str] = mapped_column(String(120), default="")
    value: Mapped[float] = mapped_column(Float, default=0)
    reason: Mapped[str] = mapped_column(Text, default="")
    reason_clarified: Mapped[bool] = mapped_column(Boolean, default=False)
    attachment_provided: Mapped[bool] = mapped_column(Boolean, default=False)
    items: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    cashier: Mapped[Cashier | None] = relationship("Cashier")

    @property
    def name_display(self) -> str:
        return self.cashier.name if self.cashier else self.cashier_name


# ============================================================
#  الوحدة 7: العملاء والفروع والموردون (بيانات أساسية + مالية)
# ============================================================

class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    address: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CustomerDebt(Base):
    """مديونية عميل في فترة معينة.

    السداد خلال الفترة = رصيد بداية + مبيعات - رصيد نهاية (يُحسب في التقرير).
    """

    __tablename__ = "customer_debts"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(150), default="")
    opening_debt: Mapped[float] = mapped_column(Float, default=0)
    closing_debt: Mapped[float] = mapped_column(Float, default=0)
    sales_amount: Mapped[float] = mapped_column(Float, default=0)  # مبيعات الفترة لهذا العميل
    notes: Mapped[str] = mapped_column(Text, default="")

    customer: Mapped[Customer | None] = relationship("Customer")


class SupplierDebt(Base):
    """مديونية مورد في فترة معينة — تُحسب نسبة السداد في التقرير."""

    __tablename__ = "supplier_debts"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"), index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    supplier_name: Mapped[str] = mapped_column(String(150), default="")
    opening_debt: Mapped[float] = mapped_column(Float, default=0)
    closing_debt: Mapped[float] = mapped_column(Float, default=0)
    purchases_amount: Mapped[float] = mapped_column(Float, default=0)  # مشتريات الفترة
    notes: Mapped[str] = mapped_column(Text, default="")

    supplier: Mapped[Supplier | None] = relationship("Supplier")


# ============================================================
#  الوحدة 8: الموظفون والسلف
# ============================================================

class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str] = mapped_column(String(40), default="")
    job_title: Mapped[str] = mapped_column(String(120), default="")
    salary: Mapped[float] = mapped_column(Float, default=0)
    hire_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    advances: Mapped[list["EmployeeAdvance"]] = relationship(
        "EmployeeAdvance", back_populates="employee", cascade="all, delete-orphan"
    )
    deductions: Mapped[list["EmployeeDeduction"]] = relationship(
        "EmployeeDeduction", back_populates="employee", cascade="all, delete-orphan"
    )


class EmployeeAdvance(Base):
    """سلفة موظف (قرض من الإدارة يُقتطع من الراتب)."""

    __tablename__ = "employee_advances"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    advance_date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[float] = mapped_column(Float, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    employee: Mapped[Employee] = relationship("Employee", back_populates="advances")


class EmployeeDeduction(Base):
    """خصم من راتب موظف (تأخير، إتلاف، غياب...)."""

    __tablename__ = "employee_deductions"

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    deduction_date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[float] = mapped_column(Float, default=0)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    employee: Mapped[Employee] = relationship("Employee", back_populates="deductions")
