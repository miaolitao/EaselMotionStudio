@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 goto use_py
where python >nul 2>nul
if %errorlevel%==0 goto use_python
echo 找不到 Python：请先安装 Python 3.9+（https://www.python.org/downloads/）
goto end

:use_py
py -3 server\main.py
goto end

:use_python
python server\main.py

:end
pause