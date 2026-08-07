import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# عند التجميع في حزمة ويندوز (PyInstaller) تشير المسارات إلى المجلد المؤقت للموارد
FROZEN = getattr(sys, "frozen", False)

if FROZEN:
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

# البيانات القابلة للتعديل (قاعدة البيانات) تُحفظ في مجلد مستقر:
#  - أثناء التطوير: بجانب المشروع كما كان
#  - كحزمة ويندوز: داخل مجلد بيانات المستخدم (AppData) حتى لا تُمسح مع التحديثات
if FROZEN:
    DATA_DIR = Path(os.getenv("APP_DATA_DIR", Path(os.environ.get("APPDATA", Path.home())) / "RestaurantManager"))
else:
    DATA_DIR = BASE_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{DATA_DIR / 'restaurant.db'}"
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-me-in-production-12345")

IS_SQLITE = DATABASE_URL.startswith("sqlite")

# على السحابة الجلسات HTTPS دائماً؛ محلياً يُترك حراً حتى يعمل على http
# (Render يضبط متغير RENDER=true تلقائياً)
_in_cloud = os.getenv("RENDER", "").lower() == "true" or not IS_SQLITE
SESSION_HTTPS_ONLY = os.getenv("SESSION_HTTPS_ONLY", "true" if _in_cloud else "false").lower() == "true"

# الرابط العام للموقع (يُستخدم في sitemap.xml فقط، اختياري)
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")
