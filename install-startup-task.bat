@echo off
setlocal
cd /d "%~dp0"

if not exist "dist\lan-device-monitor.exe" (
  echo Missing dist\lan-device-monitor.exe. Run build-windows.bat first.
  exit /b 1
)
if not exist "config\config.yaml" (
  echo Missing config\config.yaml. Copy and edit config\config.example.yaml first.
  exit /b 1
)

schtasks /Create /F /SC ONSTART /RU SYSTEM /RL HIGHEST ^
  /TN "LanDeviceMonitor" /TR "%CD%\run-monitor.bat"
if errorlevel 1 (
  echo Failed. Right-click this file and choose Run as administrator.
  exit /b 1
)

schtasks /Run /TN "LanDeviceMonitor"
echo Startup task installed and started.
