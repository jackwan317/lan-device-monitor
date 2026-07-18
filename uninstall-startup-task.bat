@echo off
schtasks /End /TN "LanDeviceMonitor" >nul 2>nul
schtasks /Delete /F /TN "LanDeviceMonitor"
