@echo off
cd /d "%~dp0"

rem 优先使用本机已装好引擎的 Anaconda（64 位）
set "PYW="
for %%P in (
    "C:\Users\Admin\anaconda3\pythonw.exe"
    "%USERPROFILE%\anaconda3\pythonw.exe"
    "%USERPROFILE%\miniconda3\pythonw.exe"
    "C:\ProgramData\anaconda3\pythonw.exe"
    "C:\ProgramData\miniconda3\pythonw.exe"
    "D:\anaconda3\pythonw.exe"
    "E:\anaconda3\pythonw.exe"
) do (
    if not defined PYW if exist %%P set "PYW=%%~P"
)

if not defined PYW (
    echo [X] 没有找到 64 位 Anaconda，无法启动。
    echo     请先安装 Anaconda：https://www.anaconda.com/download
    pause
    exit /b 1
)

start "" "%PYW%" "%~dp0语音转文字本地版GUI.pyw"
exit /b 0
