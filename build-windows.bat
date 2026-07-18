@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  py -3.8 -m venv .venv
  if errorlevel 1 goto :error
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade "pip<25"
if errorlevel 1 goto :error
python -m pip install -r requirements-dev.txt
if errorlevel 1 goto :error

python -m pytest
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm --clean --onefile --console ^
  --name lan-device-monitor ^
  --paths . ^
  --collect-all yaml ^
  lan_device_monitor.py
if errorlevel 1 goto :error

copy /Y config\config.example.yaml dist\config.example.yaml >nul
echo.
echo Build succeeded: dist\lan-device-monitor.exe
exit /b 0

:error
echo.
echo Build failed. See errors above.
exit /b 1
