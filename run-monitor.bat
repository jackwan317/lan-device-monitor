@echo off
cd /d "%~dp0"
dist\lan-device-monitor.exe run --config config\config.yaml
