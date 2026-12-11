@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=<用户目录>\AppData\Local\Programs\Python\Python312\python.exe"
set "GIT=D:\workbuddy\resources\vendor\PortableGit\mingw64\bin\git.exe"

if not exist "%PY%" (
  echo [ERROR] Python not found.
  pause
  exit /b 1
)
if not exist "%GIT%" (
  echo [ERROR] git.exe not found at "%GIT%"
  pause
  exit /b 1
)

echo.
echo [1/3] Copy + sanitize source files into GitHub release folder ...
"%PY%" "%~dp0tools\sync_opensource.py"
if errorlevel 1 (
  echo [ERROR] sync failed.
  pause
  exit /b 1
)

echo.
echo [2/3] Commit changes ...
cd /d "%~dp0GitHub开源版"
"%GIT%" add -A
"%GIT%" diff --cached --quiet
if errorlevel 1 (
  "%GIT%" commit -m "同步最新代码"
  if errorlevel 1 (
    echo [ERROR] commit failed.
    pause
    exit /b 1
  )
) else (
  echo No changes to commit.
)

echo.
echo [3/3] Push to GitHub (origin/main) ...
"%GIT%" push origin main
if errorlevel 1 (
  echo [ERROR] push failed. Check network / credentials.
  pause
  exit /b 1
)

echo.
echo SUCCESS: GitHub repository is up to date.
pause
