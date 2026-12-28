@echo off
rem Bassislager unter Windows starten. Beim ersten Mal wird alles Noetige geladen.
rem Auch vom Handy im WLAN erreichbar:  start.bat --host 0.0.0.0
setlocal
cd /d "%~dp0"
title Bassislager
set "PATH=%~dp0tools\uv;%~dp0tools\ffmpeg;%~dp0tools\deno;%PATH%"
set "UV_PYTHON_PREFERENCE=only-managed"
set "PYTHONUTF8=1"

powershell -NoProfile -ExecutionPolicy Bypass -File "windows\setup.ps1"
if errorlevel 1 goto failed

if not exist ".venv" echo Pakete werden geladen, das sind mehrere Gigabyte. Bitte dieses Fenster offen lassen.
uv sync --frozen --no-dev
if errorlevel 1 goto failed

echo.
echo Bassislager laeuft, solange dieses Fenster offen ist. Beenden: Fenster schliessen.
echo.
set "BASSTEACHER_LOOP=1"
set "OPEN=--open"
echo Grafikkarte wird geprueft ...
:run
".venv\Scripts\python.exe" -m bassteacher --host 127.0.0.1 %OPEN% %*
set "CODE=%errorlevel%"
set "OPEN="
if "%CODE%"=="42" goto run
if "%CODE%"=="0" exit /b 0

:failed
echo.
echo Das hat nicht geklappt. Die Meldung oben sagt, woran es lag.
pause
exit /b 1
