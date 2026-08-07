# ============================================================
#  Windows package build (PyInstaller)
#  Run:  powershell -ExecutionPolicy Bypass -File build_exe.ps1
#  Output: dist\RestaurantManager\RestaurantManager.exe
#
#  NOTE: keep this file ASCII-only (no Arabic) because Windows
#  PowerShell 5.1 reads .ps1 files without UTF-8 BOM as ANSI.
# ============================================================

$ErrorActionPreference = "Stop"
# NOTE: use the real Python path; the "py" launcher is often just a broken
# Microsoft Store stub on this machine.
$Py = "C:\Users\WIN11-24H2GPT\AppData\Local\Programs\Python\Python312\python.exe"

Write-Host "==> Installing/upgrading PyInstaller"
& $Py -m pip install --upgrade pyinstaller
if (-not $?) { exit 1 }

Write-Host "==> Cleaning previous build outputs"
Remove-Item -Recurse -Force "build", "dist", "RestaurantManager.spec" -ErrorAction SilentlyContinue

Write-Host "==> Building package (this may take several minutes)"
& $Py -m PyInstaller --noconfirm --clean --noconsole `
    --name "RestaurantManager" `
    --icon "app.ico" `
    --add-data "app;app" `
    --hidden-import "uvicorn.logging" `
    --hidden-import "uvicorn.loops.auto" `
    --hidden-import "uvicorn.loops.asyncio" `
    --hidden-import "uvicorn.protocols.http.auto" `
    --hidden-import "uvicorn.protocols.http.h11_impl" `
    --hidden-import "uvicorn.protocols.websockets.auto" `
    --hidden-import "uvicorn.lifespan.on" `
    --hidden-import "uvicorn.lifespan.off" `
    launcher.py
if (-not $?) { exit 1 }

Write-Host ""
Write-Host "Build finished successfully."
Write-Host "App: dist\RestaurantManager\RestaurantManager.exe"
Write-Host "To distribute: copy the whole RestaurantManager folder."
Write-Host "Data is saved under: %APPDATA%\RestaurantManager\restaurant.db"
