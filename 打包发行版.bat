@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  铁锈地图编辑器 - 打包发行版（文件夹 onedir）
echo ============================================
echo.
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] 找不到 .venv\Scripts\python.exe
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import PyInstaller" 2>nul
if errorlevel 1 (
  echo [ERROR] 未安装 PyInstaller，请先运行：
  echo   uv pip install --python .venv\Scripts\python.exe pyinstaller
  pause
  exit /b 1
)
echo [1/4] 清理旧的构建缓存...
if exist "build\铁锈地图编辑器_发行版" rmdir /s /q "build\铁锈地图编辑器_发行版"
echo [2/4] PyInstaller 打包中（首次约需 1-3 分钟）...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean ^
  --distpath "发行版" --workpath "build\铁锈地图编辑器_发行版" ^
  "铁锈地图编辑器_发行版.spec"
if errorlevel 1 (
  echo [ERROR] 打包失败
  pause
  exit /b 1
)
echo [3/4] 复制 config / examples / 教程到 exe 同级目录...
xcopy "config" "发行版\铁锈地图编辑器\config\" /E /I /Y /Q >nul
xcopy "examples" "发行版\铁锈地图编辑器\examples\" /E /I /Y /Q >nul
copy /Y "docs\连接AI教程.md" "发行版\铁锈地图编辑器\连接AI教程.md" >nul
echo [4/4] 完成。
echo.
echo 发行版目录： %~dp0发行版\铁锈地图编辑器\
echo 主程序：     铁锈地图编辑器.exe
echo 配置文件：   config\ （可直接编辑，改完无需重新打包）
echo.
pause
