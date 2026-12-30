@echo off
rem Bassislager unter Windows starten. Beim ersten Mal wird alles Noetige geladen.
rem Auch vom Handy im WLAN erreichbar:  start.bat --host 0.0.0.0
setlocal
title Bassislager
rem Netzwerkpfade kann cmd nicht als Ordner nutzen. Liegt der Ordner in WSL, startet dort start.sh.
if "%~d0"=="\\" goto network
cd /d "%~dp0"
if not exist "windows\setup.ps1" goto incomplete
set "PATH=%~dp0tools\uv;%~dp0tools\ffmpeg;%~dp0tools\deno;%PATH%"
set "UV_PYTHON_PREFERENCE=only-managed"
set "PYTHONUTF8=1"

powershell -NoProfile -ExecutionPolicy Bypass -File "windows\setup.ps1"
if not "%errorlevel%"=="0" goto failed

rem Neue Version? Der Block ist vor dem Update komplett gelesen, danach startet diese Datei von vorn.
if exist ".venv\Scripts\python.exe" if not defined BASSISLAGER_UPDATED (
    ".venv\Scripts\python.exe" -m bassislager.upgrade
    if errorlevel 43 if not errorlevel 44 (
        set "BASSISLAGER_UPDATED=1"
        "%~f0" %*
    )
)

if not exist ".venv" echo Pakete werden geladen, das sind mehrere Gigabyte. Bitte dieses Fenster offen lassen.
uv sync --frozen --no-dev
if not "%errorlevel%"=="0" goto failed

echo.
echo Bassislager laeuft, solange dieses Fenster offen ist. Beenden: Fenster schliessen.
echo.
set "BASSISLAGER_LOOP=1"
set "OPEN=--open"
echo Grafikkarte wird geprueft ...
:run
".venv\Scripts\python.exe" -m bassislager --host 127.0.0.1 %OPEN% %*
set "CODE=%errorlevel%"
set "OPEN="
if "%CODE%"=="42" goto run
if "%CODE%"=="0" exit /b 0
goto failed

:network
rem \\wsl.localhost\Ubuntu\home\... in Server, Distribution und Pfad zerlegen
for /f "tokens=1,2,* delims=\" %%a in ("%~dp0") do (
    set "SERVER=%%a"
    set "DISTRO=%%b"
    set "FOLDER=/%%c"
)
if /i "%SERVER%"=="wsl.localhost" goto wsl
if /i "%SERVER%"=="wsl$" goto wsl
echo.
echo start.bat laeuft nicht von einem Netzlaufwerk.
echo Bitte den Ordner auf ein Windows-Laufwerk legen, z. B. C:\Bassislager, und start.bat dort starten.
pause
exit /b 1

:wsl
cls
wsl.exe -d %DISTRO% --cd "%FOLDER:\=/%" -- bash -l ./start.sh %*
set "CODE=%errorlevel%"
rem 130: mit Strg+C beendet
if "%CODE%"=="0" exit /b 0
if "%CODE%"=="130" exit /b 0
goto failed

:incomplete
echo.
echo Es fehlen Dateien neben start.bat. Bitte das ZIP zuerst ganz entpacken und start.bat dort starten.
pause
exit /b 1

:failed
echo.
echo Das hat nicht geklappt. Die Meldung oben sagt, woran es lag.
pause
exit /b 1
