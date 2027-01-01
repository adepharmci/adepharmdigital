@echo off
rem Lance ADEPHARM sur cet ordinateur, pour un essai : donnees dans le fichier adepharm-local.db, rien n'est envoye en ligne.
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python est introuvable. Installez-le depuis https://www.python.org/downloads/ en cochant "Add Python to PATH", puis relancez.
  goto :fail
)
if not exist ".venv\Scripts\python.exe" (
  echo Premiere utilisation : preparation, environ deux minutes...
  %PY% -m venv .venv || goto :fail
)
fc /b requirements.txt .venv\installe.txt >nul 2>nul
if errorlevel 1 (
  echo Installation des composants...
  .venv\Scripts\python -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto :fail
  copy /y requirements.txt .venv\installe.txt >nul
)
if not exist "static\index.html" if not exist "frontend\dist\index.html" (
  where npm >nul 2>nul || (echo L'interface n'est pas construite et Node.js est absent : installez-le depuis https://nodejs.org puis relancez. & goto :fail)
  pushd frontend
  call npm ci --no-audit --no-fund || (popd & goto :fail)
  call npm run build || (popd & goto :fail)
  popd
)
set ADEPHARM_LOCAL=1
set PYTHONUTF8=1
if not defined PORT set PORT=8000
echo.
echo ADEPHARM demarre sur http://localhost:%PORT%
if not exist adepharm-local.db echo Premiere connexion : identifiant admin, mot de passe admin1234, a changer tout de suite.
echo Gardez cette fenetre ouverte. Pour arreter : fermez-la.
echo.
if not defined ADEPHARM_SANS_NAVIGATEUR start "" /min cmd /c "timeout /t 4 /nobreak >nul & start http://localhost:%PORT%"
.venv\Scripts\python app.py
:fail
echo.
pause
exit /b 1
