@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python est introuvable.
  echo Installez-le depuis https://www.python.org/downloads/ en cochant "Add Python to PATH", puis relancez ce fichier.
  pause
  exit /b
)
if not exist .venv ( python -m venv .venv )
call .venv\Scripts\activate
pip install -q -r requirements-local.txt
python app.py
pause
