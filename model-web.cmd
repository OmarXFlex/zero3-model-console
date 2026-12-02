@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m zero3.web %*
  exit /b
)
if exist ".build\web-venv\Scripts\python.exe" (
  ".build\web-venv\Scripts\python.exe" -m zero3.web %*
  exit /b
)
py -3 -m zero3.web %*
