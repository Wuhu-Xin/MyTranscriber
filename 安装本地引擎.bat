@echo off
setlocal enabledelayedexpansion
title 安装本地识别引擎（只需运行一次）
cd /d "%~dp0"

rem ===== 查找 Python =====
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

echo ==================================================
echo   本地离线识别引擎安装器（只需成功运行一次）
echo   之后识别全部在本机完成，不联网、不限次数
echo ==================================================
echo.
echo [1/2] 正在安装 faster-whisper 引擎（约几十MB，视网速1~5分钟）...
"%PY%" -m pip install faster-whisper
if errorlevel 1 (
    echo.
    echo 安装失败。最常见原因是网络问题，请重试本文件 1~2 次。
    echo 若反复失败，可改用国内镜像，按住Win+R输入cmd回车，然后粘贴：
    echo   py -m pip install faster-whisper -i https://pypi.tuna.tsinghua.edu.cn/simple
    pause
    exit /b 1
)

echo.
echo [2/2] 测试引擎...
"%PY%" -X utf8 -c "import faster_whisper; print('OK - 本地引擎安装成功!')"
echo.
echo ==================================================
echo   安装完成! 以后直接双击【语音转文字本地版GUI.pyw】
echo   首次识别会自动下载一次模型（约460MB），之后完全离线
echo ==================================================
pause
exit /b

:nopython
echo ==================================================
echo   没有检测到 Python!
echo   请安装: https://www.python.org/downloads/
echo   安装时务必勾选 "Add Python to PATH"
echo ==================================================
pause
exit /b
