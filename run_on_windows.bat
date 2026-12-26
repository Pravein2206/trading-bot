@echo off
cd /d "%~dp0"
where py >nul 2>nul && (py -3 bot.py) || (python bot.py)
if errorlevel 1 (
  echo.
  echo The bot stopped. Read the message above.
  pause
  exit /b 1
)
where py >nul 2>nul && (py -3 day_bot.py) || (python day_bot.py)
start "" "docs\index.html"
pause
