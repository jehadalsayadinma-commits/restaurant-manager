"""مشغّل التطبيق المحلي (حزمة ويندوز): يفتح المتصفح تلقائياً على الخادم.

ملاحظة: نستورد التطبيق مباشرة (وليس بسلسلة نصية) حتى يلتقطه PyInstaller
عند تحليل الاستيرادات ويضمّنه في الحزمة.
"""
import os
import sys
import threading
import webbrowser
from pathlib import Path

# في وضع الحزمة النافذة (بدون كونسول) يكون stdout/stderr بلا قيمة،
# وuvicorn يستدعي sys.stdout.isatty() أثناء التهيئة فيتعطل.
# لذلك نعيد توجيه المخرجات إلى ملف سجل.
if getattr(sys, "frozen", False) and sys.stdout is None:
    _log_dir = Path(os.getenv("APPDATA", Path.home())) / "RestaurantManager"
    _log_dir.mkdir(parents=True, exist_ok=True)
    _log = open(_log_dir / "launcher.log", "a", encoding="utf-8")
    sys.stdout = _log
    sys.stderr = _log

import uvicorn

from app.main import app

HOST = "127.0.0.1"
PORT = int(os.getenv("PORT", "8000"))


def open_browser():
    webbrowser.open(f"http://{HOST}:{PORT}")


if __name__ == "__main__":
    threading.Timer(1.2, open_browser).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
