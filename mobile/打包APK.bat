@echo off
chcp 65001 >nul
REM ===========================================================
REM 铁锈地图编辑器 · 手机版 APK 打包脚本
REM 一键完成：构建前端 -> 同步到 Android 工程 -> 编译 APK -> 复制到 releases
REM
REM 依赖软件位置（都已装在 D:\TRAE实验项目\需安装软件\ 下）：
REM   JDK21   : <JDK21目录>
REM   Gradle  : <Gradle目录>
REM   Android : <AndroidSDK目录>
REM
REM 关键坑（已在工程配置中固化，勿删）：
REM   - capacitor.config.json 而非 .ts（CLI 与 TS 版本冲突）
REM   - gradle.properties: overridePathCheck（路径含中文）+ sdkDownload=false（代理下 Java 不自动下 SDK）
REM   - init.gradle 用阿里云镜像（Java HTTP 直连外网 PKIX 证书失败）
REM   - 必须用 JDK21（capacitor-filesystem 插件要求）
REM ===========================================================
setlocal

set ROOT=<项目目录>\mobile
set JAVA_HOME=<JDK21目录>
set ANDROID_HOME=<AndroidSDK目录>
set ANDROID_SDK_ROOT=%ANDROID_HOME%
set GRADLE=<Gradle目录>\bin\gradle.bat
set PATH=%JAVA_HOME%\bin;%PATH%

cd /d "%ROOT%"
if errorlevel 1 goto :err

echo.
echo [1/4] 构建前端...
call npm run build
if errorlevel 1 goto :err

echo.
echo [2/4] 同步资源到 Android 工程...
call npx cap sync android
if errorlevel 1 goto :err

echo.
echo [3/4] 编译 APK（首次较慢，需拉依赖）...
cd /d "%ROOT%\android"
call "%GRADLE%" -I init.gradle assembleDebug --no-daemon
if errorlevel 1 goto :err

echo.
echo [4/4] 复制 APK 到 releases...
cd /d "%ROOT%"
mkdir releases 2>nul
copy /Y "android\app\build\outputs\apk\debug\app-debug.apk" "releases\铁锈地图编辑器-手机版-v0.1.apk" >nul
if errorlevel 1 goto :err

echo.
echo ========== 打包完成 ==========
dir releases\铁锈地图编辑器-手机版-v0.1.apk
echo 安装到手机：把上面这个 apk 传到手机点击安装即可（首次需允许"安装未知来源应用"）
goto :end

:err
echo.
echo ========== 打包失败，请查看上方错误信息 ==========
exit /b 1

:end
endlocal
