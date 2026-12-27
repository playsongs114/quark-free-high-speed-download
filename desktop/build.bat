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
python -m pip install --quiet --upgrade pyinstaller requests
if errorlevel 1 goto fail
rem 拖拽支持（可选）：装不上不中断构建，GUI 会静默降级
python -m pip install --quiet tkinterdnd2 || echo [警告] tkinterdnd2 安装失败，拖拽功能将降级
set DND_ARGS=
python -c "import tkinterdnd2" 2>nul && set DND_ARGS=--collect-all tkinterdnd2

echo [2/3] 清理旧产物...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist PLAYSONGS.spec del /q PLAYSONGS.spec

echo [3/3] 构建单文件 exe...
rem 瘦身说明（保守排除，逐个确认 GUI/引擎不用）：
rem   PIL          只有 --shot 截图演示用，运行时不用（排除省几 MB）
rem   unittest/test/pydoc/lib2to3/idlelib/tkinter.test/tkinter.tix
rem                测试与开发工具，运行时不用
rem   turtle/turtledemo/ensurepip/venv/antigravity  同上
rem 不用 UPX（--noupx）：避免杀软误报。--strip 去符号表。
python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --name PLAYSONGS ^
  --icon app.ico ^
  --strip --noupx ^
  --add-data "IAmMusic.ttf;." ^
  --paths "..\scripts" ^
  --hidden-import quark_dl ^
  --hidden-import download_engine ^
  --hidden-import requests ^
  --hidden-import urllib3 ^
  --hidden-import charset_normalizer ^
  --exclude-module PIL ^
  --exclude-module unittest ^
  --exclude-module test ^
  --exclude-module pydoc ^
  --exclude-module lib2to3 ^
  --exclude-module idlelib ^
  --exclude-module tkinter.test ^
  --exclude-module tkinter.tix ^
  --exclude-module turtle ^
  --exclude-module turtledemo ^
  --exclude-module ensurepip ^
  --exclude-module venv ^
  --exclude-module antigravity ^
  %DND_ARGS% ^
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
