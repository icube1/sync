@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Hermes TTS: per-sentence speech + rebuild
echo   Close Hermes BEFORE running this file.
echo ============================================
echo.

powershell -NoProfile -Command "if (Get-Process -Name Hermes -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
if errorlevel 1 goto running

echo [1/3] applying patch to sources
python tts_sentence_patch.py apply
if errorlevel 1 goto fail

echo.
echo [2/3] building the app, this takes several minutes
python tts_sentence_patch.py build
if errorlevel 1 goto fail

echo.
echo [3/3] starting Hermes
start "" "C:\Users\USER\AppData\Local\hermes\hermes-agent\apps\desktop\release\win-unpacked\Hermes.exe"
echo.
echo Done. First spoken sentence starts in 1-3 seconds.
timeout /t 6 >nul
exit /b 0

:running
echo [!] Hermes is running. Close it and run this file again.
echo.
pause
exit /b 1

:fail
echo.
echo [!] Failed - see the error text above.
pause
exit /b 1
