@echo off
setlocal EnableExtensions
call "%~dp0ensure_python.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
set "PYW=%PY%"
for %%I in ("%PY%") do if exist "%%~dpIpythonw.exe" set "PYW=%%~dpIpythonw.exe"
if "%~1"=="" (
  start "" "%PYW%" "%~dp0重云\chart_tool.py"
) else (
  start "" "%PYW%" "%~dp0重云\chart_tool.py" "%~1"
)
