@echo off
setlocal
cd /d "%~dp0"
echo [1/2] Installation des dependances...
call npm install --no-audit --no-fund
if errorlevel 1 goto :fail
echo [2/2] Creation de l'installateur Windows...
call npx electron-builder --win --x64 --publish never
if errorlevel 1 goto :fail
echo.
echo Termine : l'installateur est dans desktop\release\
exit /b 0
:fail
echo.
echo ECHEC : voir le message ci-dessus.
exit /b 1
