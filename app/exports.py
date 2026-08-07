"""تصدير التقارير إلى إكسل و PDF مع دعم كامل للغة العربية."""

import io
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .context import fmt_number

BASE_DIR = Path(__file__).resolve().parent.parent

NAVY = "1B2745"
ORANGE = "F97316"
LIGHT = "F1F5F9"
WHITE = "FFFFFF"

_thin = Side(style="thin", color="CBD5E1")
_BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
_HEADER_FILL = PatternFill("solid", fgColor=NAVY)
_ALT_FILL = PatternFill("solid", fgColor=LIGHT)


def _safe_sheet_name(name: str) -> str:
    """تنظيف اسم ورقة إكسل من الأحرف غير المسموح بها."""
    clean = "".join(ch for ch in str(name)[:30] if ch not in "[]:*?/\\")
    return clean.strip() or "ورقة"


def excel_multi_export(title: str, sheets: list[tuple[str, str, list, list]], filename: str):
    """تصدير عدة أوراق في ملف إكسل واحد.
    sheets: قائمة من (اسم الورقة, العنوان, columns, rows).
    """
    wb = Workbook()
    for i, (sheet_title, sheet_header, columns, rows) in enumerate(sheets):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = _safe_sheet_name(sheet_title)
        _fill_sheet(ws, sheet_header, columns, rows)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf, filename


def _fill_sheet(ws, title: str, columns: list[tuple[str, str]], rows: list[list]):
    """تعبئة ورقة عمل واحدة (ترويسة + رؤوس + بيانات)."""
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(columns))
    c = ws.cell(row=1, column=1, value=title)
    c.font = Font(bold=True, size=14, color=WHITE)
    c.fill = PatternFill("solid", fgColor=NAVY)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    for j, (_, label) in enumerate(columns, start=1):
        cell = ws.cell(row=2, column=j, value=label)
        cell.font = Font(bold=True, color=WHITE)
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER
    ws.row_dimensions[2].height = 24

    for i, row in enumerate(rows, start=3):
        for j, (key, _) in enumerate(columns, start=1):
            value = row[j - 1] if j - 1 < len(row) else ""
            cell = ws.cell(row=i, column=j, value=value)
            if key.startswith("r") and isinstance(value, (int, float)):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="left")
            else:
                cell.alignment = Alignment(horizontal="right")
            cell.border = _BORDER
            if i % 2 == 1:
                cell.fill = _ALT_FILL

    for j, (_, label) in enumerate(columns, start=1):
        width = max(10, len(label) * 2 + 6)
        ws.column_dimensions[get_column_letter(j)].width = min(width, 30)


def excel_export(title: str, columns: list[tuple[str, str]], rows: list[list], filename: str):
    """تصدير جدول إلى ملف إكسل.
    columns: قائمة من (المفتاح، عنوان العمود). rows: قائمة صفوف بقيم.
    المفتاح إن وُجد (تبدأ بحرف r) يُنسّق كرقم.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = _safe_sheet_name(title)

    # ---------- الترويسة العلوية ----------
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(columns))
    c = ws.cell(row=1, column=1, value=title)
    c.font = Font(bold=True, size=14, color=WHITE)
    c.fill = PatternFill("solid", fgColor=NAVY)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    # ---------- رؤوس الأعمدة ----------
    for j, (_, label) in enumerate(columns, start=1):
        cell = ws.cell(row=2, column=j, value=label)
        cell.font = Font(bold=True, color=WHITE)
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER
    ws.row_dimensions[2].height = 24

    # ---------- البيانات ----------
    for i, row in enumerate(rows, start=3):
        for j, (key, _) in enumerate(columns, start=1):
            value = row[j - 1] if j - 1 < len(row) else ""
            cell = ws.cell(row=i, column=j, value=value)
            if key.startswith("r") and isinstance(value, (int, float)):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="left")
            else:
                cell.alignment = Alignment(horizontal="right")
            cell.border = _BORDER
            if i % 2 == 1:
                cell.fill = _ALT_FILL

    # ---------- عرض الأعمدة ----------
    for j, (_, label) in enumerate(columns, start=1):
        width = max(10, len(label) * 2 + 6)
        ws.column_dimensions[get_column_letter(j)].width = min(width, 30)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf, filename


# ============================================================
#  PDF
# ============================================================

_arabic_reshaper = None
_bidi_algorithm = None


def _load_arabic():
    """تحميل أدوات تشكيل النص العربي مرة واحدة."""
    global _arabic_reshaper, _bidi_algorithm
    if _arabic_reshaper is None:
        import arabic_reshaper
        from bidi.algorithm import get_display
        _arabic_reshaper = arabic_reshaper
        _bidi_algorithm = get_display
    return _arabic_reshaper, _bidi_algorithm


def _find_font() -> str:
    """إيجاد خط يدعم العربية. نفضل خطاً مجلداً ثم خطوط النظام."""
    candidates = [
        BASE_DIR / "app" / "static" / "fonts" / "Cairo-Regular.ttf",
        BASE_DIR / "app" / "static" / "fonts" / "cairo-regular.ttf",
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansArabic-Regular.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return ""


def _ar(text) -> str:
    """تحويل نص عربي إلى صيغة منطقية للعرض داخل PDF."""
    text = str(text or "")
    try:
        reshape, bidi = _load_arabic()
        return bidi(reshape.reshape(text))
    except Exception:
        return text


def _pdf_font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    path = _find_font()
    if path and "Cairo" not in path and "cairo" not in path and "DejaVu" not in path and "Noto" not in path:
        # خط نظام يدعم العربية
        key = "ArFont"
        try:
            pdfmetrics.registerFont(TTFont(key, path))
            return key
        except Exception:
            pass
    return "Helvetica"


def pdf_export(title: str, columns: list[tuple[str, str]], rows: list[list], filename: str):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    _load_arabic()
    page = landscape(A4)
    page_w, page_h = page
    margin = 10 * mm

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=page)
    c.setTitle(title)

    font_name = "Helvetica"
    font_path = _find_font()
    if font_path and "Cairo" in font_path.lower():
        try:
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            pdfmetrics.registerFont(TTFont("Cairo", font_path))
            pdfmetrics.registerFont(TTFont("Cairo-Bold", str(font_path).replace("Regular", "Bold")))
            font_name = "Cairo"
        except Exception:
            font_name = "Helvetica"

    def draw_text(x, y, text, size=10, bold=False, color=colors.HexColor("#1e293b"), center=False):
        c.setFont(font_name if not bold else (font_name if font_name == "Helvetica" else font_name + "-Bold"), size)
        c.setFillColor(color)
        if bold and font_name == "Helvetica":
            c.setFont("Helvetica-Bold", size)
        txt = _ar(text)
        if center:
            c.drawCentredString(x, y, txt)
        else:
            c.drawString(x, y, txt)

    # ---------- الترويسة ----------
    c.setFillColor(colors.HexColor("#" + NAVY))
    c.rect(0, page_h - 22 * mm, page_w, 22 * mm, stroke=0, fill=1)
    draw_text(margin, page_h - 13 * mm, title, size=15, bold=True, color=colors.white)
    from datetime import datetime
    draw_text(page_w - margin, page_h - 13 * mm, f"تاريخ التقرير: {datetime.now():%Y-%m-%d}", size=8, color=colors.white, center=True)

    # ---------- أبعاد الجدول ----------
    n_cols = len(columns)
    table_w = page_w - 2 * margin
    col_w = table_w / n_cols
    header_h = 9 * mm
    row_h = 7 * mm
    y_top = page_h - 22 * mm - 4 * mm
    y = y_top

    # رأس الجدول
    c.setFillColor(colors.HexColor("#" + ORANGE))
    c.rect(margin, y - header_h, table_w, header_h, stroke=0, fill=1)
    for j, (_, label) in enumerate(columns):
        draw_text(margin + j * col_w + 2 * mm, y - header_h + 3.5 * mm, label, size=9, bold=True, color=colors.white)
    y -= header_h

    # الصفوف
    for i, row in enumerate(rows):
        if y - row_h < margin:
            c.showPage()
            c.setFillColor(colors.HexColor("#" + NAVY))
            c.rect(0, page_h - 22 * mm, page_w, 22 * mm, stroke=0, fill=1)
            draw_text(margin, page_h - 13 * mm, f"{title} (تابع)", size=15, bold=True, color=colors.white)
            y = page_h - 22 * mm - 4 * mm
            c.setFillColor(colors.HexColor("#" + ORANGE))
            c.rect(margin, y - header_h, table_w, header_h, stroke=0, fill=1)
            for j, (_, label) in enumerate(columns):
                draw_text(margin + j * col_w + 2 * mm, y - header_h + 3.5 * mm, label, size=9, bold=True, color=colors.white)
            y -= header_h
        if i % 2 == 0:
            c.setFillColor(colors.HexColor("#" + LIGHT))
            c.rect(margin, y - row_h, table_w, row_h, stroke=0, fill=1)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.4)
        c.rect(margin, y - row_h, table_w, row_h, stroke=1, fill=0)
        for j, (key, _) in enumerate(columns):
            value = row[j - 1] if j - 1 < len(row) else ""
            text = fmt_number(value) if key.startswith("r") and isinstance(value, (int, float)) else str(value)
            draw_text(margin + j * col_w + 2 * mm, y - row_h + 3 * mm, text, size=8)
        y -= row_h

    # تذييل
    draw_text(margin, 6 * mm, "تم الإنشاء بواسطة نظام إدارة المطاعم", size=8, color=colors.grey)
    c.showPage()
    c.save()
    buf.seek(0)
    return buf, filename


def pdf_sections_export(title: str, sections: list[tuple[str, list, list]], filename: str):
    """تصدير أقسام متعددة (كل قسم جدول مستقل) في ملف PDF واحد.
    sections: قائمة من (عنوان القسم, columns, rows).
    """
    from datetime import datetime

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    _load_arabic()
    page = landscape(A4)
    page_w, page_h = page
    margin = 10 * mm

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=page)
    c.setTitle(title)

    font_name = "Helvetica"
    font_path = _find_font()
    if font_path and "Cairo" in font_path.lower():
        try:
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            pdfmetrics.registerFont(TTFont("Cairo", font_path))
            pdfmetrics.registerFont(TTFont("Cairo-Bold", str(font_path).replace("Regular", "Bold")))
            font_name = "Cairo"
        except Exception:
            font_name = "Helvetica"

    def draw_text(x, y, text, size=10, bold=False, color=colors.HexColor("#1e293b"), center=False):
        c.setFont(font_name if not bold else (font_name if font_name == "Helvetica" else font_name + "-Bold"), size)
        c.setFillColor(color)
        if bold and font_name == "Helvetica":
            c.setFont("Helvetica-Bold", size)
        txt = _ar(text)
        if center:
            c.drawCentredString(x, y, txt)
        else:
            c.drawString(x, y, txt)

    # ---------- الترويسة العلوية ----------
    def draw_header(page_title, subtitle=""):
        c.setFillColor(colors.HexColor("#" + NAVY))
        c.rect(0, page_h - 22 * mm, page_w, 22 * mm, stroke=0, fill=1)
        draw_text(margin, page_h - 13 * mm, page_title, size=15, bold=True, color=colors.white)
        draw_text(page_w - margin, page_h - 13 * mm, subtitle, size=8, color=colors.white, center=True)

    draw_header(title, f"تاريخ التقرير: {datetime.now():%Y-%m-%d}")

    def draw_table_section(section_title, columns, rows):
        nonlocal font_name
        # عنوان القسم
        y = page_h - 22 * mm - 8 * mm
        draw_text(margin, y, section_title, size=12, bold=True, color=colors.HexColor("#ea580c"))

        n_cols = len(columns)
        table_w = page_w - 2 * margin
        col_w = table_w / n_cols
        header_h = 8 * mm
        row_h = 6 * mm
        y -= 4 * mm

        c.setFillColor(colors.HexColor("#" + ORANGE))
        c.rect(margin, y - header_h, table_w, header_h, stroke=0, fill=1)
        for j, (_, label) in enumerate(columns):
            draw_text(margin + j * col_w + 2 * mm, y - header_h + 3 * mm, label, size=8.5, bold=True, color=colors.white)
        y -= header_h

        for i, row in enumerate(rows):
            if y - row_h < 8 * mm:
                c.showPage()
                draw_header(title, "تابع")
                y = page_h - 22 * mm - 8 * mm
                c.setFillColor(colors.HexColor("#" + ORANGE))
                c.rect(margin, y - header_h, table_w, header_h, stroke=0, fill=1)
                for j, (_, label) in enumerate(columns):
                    draw_text(margin + j * col_w + 2 * mm, y - header_h + 3 * mm, label, size=8.5, bold=True, color=colors.white)
                y -= header_h
            if i % 2 == 0:
                c.setFillColor(colors.HexColor("#" + LIGHT))
                c.rect(margin, y - row_h, table_w, row_h, stroke=0, fill=1)
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.4)
            c.rect(margin, y - row_h, table_w, row_h, stroke=1, fill=0)
            for j, (key, _) in enumerate(columns):
                value = row[j - 1] if j - 1 < len(row) else ""
                text = fmt_number(value) if key.startswith("r") and isinstance(value, (int, float)) else str(value)
                draw_text(margin + j * col_w + 2 * mm, y - row_h + 2.5 * mm, text, size=7.5)
            y -= row_h

    for section_title, columns, rows in sections:
        draw_table_section(section_title, columns, rows)
        c.showPage()

    draw_text(margin, 6 * mm, "تم الإنشاء بواسطة نظام إدارة المطاعم", size=8, color=colors.grey)
    c.save()
    buf.seek(0)
    return buf, filename
