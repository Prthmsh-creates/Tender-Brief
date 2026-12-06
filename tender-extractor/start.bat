@echo off
cd /d "%~dp0"
if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat
if not exist .env (
  echo The file .env is missing. Copy .env.example to .env and put your Gemini key in it.
  pause
  exit /b 1
)
python run.py
pause
