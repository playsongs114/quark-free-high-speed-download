@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo   PLAYSONGS  ·  Quark Free High Speed Download
echo   一键打包脚本
echo ============================================================
echo.

echo [1/3] 安装依赖...
python -m pip install --quiet --upgrade pillow pyinstaller requests
if errorlevel 1 goto fail

echo [2/3] 清理旧产物...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist PLAYSONGS.spec del /q PLAYSONGS.spec

echo [3/3] 构建单文件 exe...
python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --name PLAYSONGS ^
  --icon app.ico ^
  --add-data "IAmMusic.ttf;." ^
  --paths "..\scripts" ^
  --hidden-import quark_dl ^
  --hidden-import download_engine ^
  --hidden-import requests ^
  --hidden-import urllib3 ^
  --hidden-import charset_normalizer ^
  playsongs_dl.py
if errorlevel 1 goto fail

echo.
echo ============================================================
echo   构建完成
echo ============================================================
dir dist\PLAYSONGS.exe
echo.
pause
exit /b 0

:fail
echo.
echo [失败] 构建中断，请检查上面的报错信息。
pause
exit /b 1
