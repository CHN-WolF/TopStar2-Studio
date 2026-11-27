@echo off
setlocal EnableExtensions
call "%~dp0ensure_python.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
if "%~1"=="" (
  echo 把 xml 铺面或文件夹拖到这个 bat 上。
  echo 可以一次拖多个，每个 xml 旁边会生成同名 qps。
  pause
  exit /b 1
)
"%PY%" "%~dp0脚本\xml_to_qps.py" %*
set "ERR=%ERRORLEVEL%"
pause
exit /b %ERR%
