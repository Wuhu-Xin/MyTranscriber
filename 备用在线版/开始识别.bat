@echo off
setlocal enabledelayedexpansion
title 语音识别助手
cd /d "%~dp0"

rem ===== 查找 Python =====
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

rem ===== 方式一：把文件直接拖到本 bat 图标上 =====
if not "%~1"=="" (
    "%PY%" -X utf8 语音转文字.py %*
    echo.
    pause
    exit /b
)

rem ===== 方式二：双击打开，把文件拖进窗口再按回车 =====
echo ==================================================
echo   语音识别助手  (SRT字幕 + TXT文本)
echo   支持批量: 拖入多个文件或整个文件夹
echo ==================================================
set "TARGET="
set /p TARGET=请把文件或文件夹拖到本窗口然后回车: 
if not defined TARGET goto done

rem 拖入多个文件时形如 "路径1" "路径2"，拆开传给程序
set "ARGS="
for %%I in (!TARGET!) do set "ARGS=!ARGS! "%%~fI""
if not defined ARGS set "ARGS="!TARGET!""

"%PY%" -X utf8 语音转文字.py !ARGS!

:done
echo.
echo 处理结束，结果在原文件旁边。
pause
exit /b

:nopython
echo ==================================================
echo   没有检测到 Python!
echo   请安装: https://www.python.org/downloads/
echo   安装时务必勾选 "Add Python to PATH"
echo   装完后重新双击本文件
echo ==================================================
pause
exit /b
