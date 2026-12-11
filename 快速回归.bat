@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Running quick regression (148 cases)...
echo.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" run_smoke.py
) else (
    python run_smoke.py
)
echo.
echo Full regression: .venv\Scripts\python.exe -m unittest discover -s rwmap/tests -q
pause
