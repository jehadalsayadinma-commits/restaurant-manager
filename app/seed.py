"""إنشاء البيانات الافتراضية عند أول تشغيل (الأدمن، الأدوار، الإعدادات)."""

import json
import os

from .auth import PERMISSION_KEYS
from .database import SessionLocal
from .models import OrderSource, Role, Setting, User

DEFAULT_SETTINGS = {
    "company_name": "مطعمي",
    "company_tagline": "نظام إدارة المطاعم المتكامل",
    "currency": "ج.م",
    "theme_default": "light",
    "footer_text": "جميع الحقوق محفوظة",
}

KPI_TEMPLATES = [
    {"key": "sales", "label": "المبيعات", "type": "money"},
    {"key": "cost_of_goods", "label": "تكلفة البضاعة المباعة", "type": "money"},
    {"key": "operating_expenses", "label": "المصروفات التشغيلية", "type": "money"},
    {"key": "gross_profit", "label": "إجمالي الربح", "type": "money"},
    {"key": "net_profit", "label": "صافي الربح", "type": "money"},
    {"key": "order_count", "label": "عدد الطلبات", "type": "number"},
    {"key": "customer_count", "label": "عدد العملاء", "type": "number"},
    {"key": "avg_order_value", "label": "متوسط قيمة الطلب", "type": "money"},
    {"key": "cash_payments", "label": "المدفوعات كاش", "type": "money"},
    {"key": "card_payments", "label": "المدفوعات بالبطاقة", "type": "money"},
    {"key": "online_payments", "label": "المدفوعات أونلاين", "type": "money"},
    {"key": "labor_cost", "label": "تكلفة العمالة", "type": "money"},
    {"key": "rent", "label": "الإيجار", "type": "money"},
    {"key": "utilities", "label": "المرافق", "type": "money"},
]

VIEW_PERMS = [k for k in PERMISSION_KEYS if k.endswith(".view")]


def seed_all() -> None:
    db = SessionLocal()
    try:
        # ---------- الإعدادات ----------
        if db.query(Setting).count() == 0:
            for k, v in DEFAULT_SETTINGS.items():
                db.add(Setting(key=k, value=v))
            db.add(Setting(key="kpi_templates", value=json.dumps(KPI_TEMPLATES, ensure_ascii=False)))

        # ---------- الأدوار ----------
        if db.query(Role).count() == 0:
            db.add_all([
                Role(name="مدير النظام", description="صلاحيات كاملة على كل شيء", is_system=True, permissions=["all"]),
                Role(name="مدير", description="كل الصلاحيات عدا إدارة المستخدمين", permissions=[k for k in PERMISSION_KEYS if k != "users.manage"]),
                Role(name="مشرف", description="عرض وإدخال وتقارير بدون حذف أو استيراد", permissions=[k for k in PERMISSION_KEYS if not k.endswith((".delete", ".import", ".manage"))]),
                Role(name="كاشير", description="إدخال بيانات الكاشير فقط", permissions=["dashboard.view", "cashier.view", "cashier.edit"]),
                Role(name="مشاهد", description="عرض فقط", permissions=VIEW_PERMS),
            ])
            db.flush()  # حفظ الأدوار قبل ربطها بالمستخدم

        # ---------- المستخدم الأدمن ----------
        admin_role = db.query(Role).filter_by(name="مدير النظام").first()
        admin_username = os.getenv("ADMIN_USERNAME", "admin").strip()
        admin_password = os.getenv("ADMIN_PASSWORD", "").strip()
        admin = db.query(User).filter_by(username=admin_username).first()
        if admin is None:
            admin = User(username=admin_username, full_name="مدير النظام", role=admin_role)
            admin.set_password(admin_password or "admin123")
            db.add(admin)
        elif admin_role is not None:
            # ضمانة أمان: حساب "admin" يبقى دائماً مدير نظام حتى لا يُقفل النظام
            # لو غيّر أحد دوره عن طريق الخطأ، يُستعاد تلقائياً عند كل إعادة تشغيل.
            admin.role = admin_role
        if admin is not None and not admin.password_hash:
            admin.set_password(admin_password or "admin123")

        # ---------- مصادر الطلبات ----------
        if db.query(OrderSource).count() == 0:
            db.add_all([
                OrderSource(name="كيتا", is_delivery_app=True, default_commission_pct=10),
                OrderSource(name="النظام", is_delivery_app=False, default_commission_pct=0),
                OrderSource(name="طلبات", is_delivery_app=True, default_commission_pct=12),
                OrderSource(name="أوبر إيتس", is_delivery_app=True, default_commission_pct=15),
                OrderSource(name="ماي ماركت", is_delivery_app=True, default_commission_pct=10),
            ])

        db.commit()
    finally:
        db.close()
