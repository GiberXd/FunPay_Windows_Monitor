@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Установка Playwright и отдельного Chromium...
py -3 -m pip install --upgrade pip
if errorlevel 1 goto err
py -3 -m pip install -r requirements.txt
if errorlevel 1 goto err
py -3 -m playwright install chromium
if errorlevel 1 goto err
echo Готово! Запустите start.bat
pause
exit /b 0
:err
echo Ошибка установки. Нужен Python 3.10+ с опцией Add Python to PATH.
pause
exit /b 1
