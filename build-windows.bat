@echo off
cd /d "%~dp0"
py -3.12 -m venv .build-env
if errorlevel 1 exit /b 1
.build-env\Scripts\python.exe -m pip install -r requirements-build.txt
if errorlevel 1 exit /b 1
.build-env\Scripts\python.exe -m PyInstaller --clean --noconfirm Modbus-Explorer.spec
pause
