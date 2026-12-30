@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  where py >nul 2>nul
  if errorlevel 1 (
    python -m venv .venv || goto error
  ) else (
    py -3 -m venv .venv || goto error
  )
)
"%PY%" -c "import serial, imageio_ffmpeg" >nul 2>nul
if errorlevel 1 (
  "%PY%" -m pip install -r requirements.txt || goto error
)
"%PY%" bridge.py --install || goto error
"%PY%" bridge.py %*
if errorlevel 1 goto error
exit /b 0
:error
echo Install Python 3.9+ and check the message above.
pause
exit /b 1
