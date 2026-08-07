"""قائمة الصلاحيات المستخدمة في النظام.

كل صلاحية عبارة عن مفتاح نصي. الدور (Role) يحتوي على قائمة بهذه المفاتيح.
الدور الذي يحتوي على "all" يملك كل الصلاحيات.
"""

PERMISSIONS = [
    ("dashboard.view", "عرض لوحة التحكم الرئيسية"),
    # الكاشير اليومي
    ("cashier.view", "عرض بيانات الكاشير اليومية"),
    ("cashier.edit", "إدخال وتعديل بيانات الكاشير"),
    ("cashier.delete", "حذف بيانات الكاشير"),
    ("cashier.reports", "عرض تقارير الكاشير"),
    ("cashier.export", "تصدير تقارير الكاشير (إكسل/PDF)"),
    # تقارير الأداء
    ("performance.view", "عرض تقارير الأداء"),
    ("performance.edit", "إدخال وتعديل بيانات الأداء"),
    ("performance.delete", "حذف بيانات الأداء"),
    ("performance.import", "استيراد ملفات إكسل/PDF"),
    ("performance.compare", "مقارنة الفترات"),
    ("performance.export", "تصدير تقارير الأداء"),
    # مقارنة الطلبات
    ("orders.view", "عرض الطلبات"),
    ("orders.edit", "إدخال وتعديل الطلبات"),
    ("orders.delete", "حذف الطلبات"),
    ("orders.compare", "مقارنة الطلبات"),
    ("orders.export", "تصدير مقارنة الطلبات"),
    # المخزون والمنتجات
    ("inventory.view", "عرض المنتجات والمخزون"),
    ("inventory.edit", "إدخال وتعديل المنتجات والمخزون"),
    ("inventory.delete", "حذف بيانات المخزون"),
    ("inventory.import", "استيراد جرد"),
    ("inventory.reports", "تقارير المخزون"),
    ("inventory.export", "تصدير تقارير المخزون"),
    # التوصيل والمندوبين
    ("delivery.view", "عرض التوصيل والمندوبين"),
    ("delivery.edit", "إدخال وتعديل بيانات التوصيل"),
    ("delivery.delete", "حذف بيانات التوصيل"),
    ("delivery.reports", "تقارير التوصيل"),
    ("delivery.export", "تصدير تقارير التوصيل"),
    # المرتجعات
    ("returns.view", "عرض المرتجعات"),
    ("returns.edit", "إدخال وتعديل المرتجعات"),
    ("returns.delete", "حذف المرتجعات"),
    ("returns.reports", "تقارير المرتجعات"),
    ("returns.export", "تصدير تقارير المرتجعات"),
    # الموظفون والسلف
    ("employees.view", "عرض الموظفين والسلف"),
    ("employees.edit", "إدخال وتعديل الموظفين والسلف"),
    ("employees.delete", "حذف بيانات الموظفين"),
    ("employees.reports", "تقارير الموظفين"),
    ("employees.export", "تصدير تقارير الموظفين"),
    # المالية (مديونية العملاء والموردين)
    ("finance.view", "عرض مديونية العملاء والموردين"),
    ("finance.edit", "إدخال مديونية العملاء والموردين"),
    ("finance.export", "تصدير البيانات المالية"),
    # التقرير الشامل
    ("reports.view", "عرض التقرير الشامل"),
    ("reports.export", "تصدير التقرير الشامل"),
    # النظام
    ("users.manage", "إدارة المستخدمين والصلاحيات"),
    ("settings.manage", "إدارة إعدادات النظام"),
]

PERMISSION_KEYS = [k for k, _ in PERMISSIONS]

ALL_PERMISSIONS = ["all"] + PERMISSION_KEYS
