@echo off
chcp 65001 >nul
cd /d "%~dp0"

if "%BOT_TOKEN%"=="" (
  echo BOT_TOKEN set نشده است.
  echo.
  echo در cmd این دستور را بزن:
  echo set BOT_TOKEN=YOUR_BOT_TOKEN
  echo سپس دوباره run_bot.bat را اجرا کن.
  pause
  exit /b 1
)

python bot.py
pause
