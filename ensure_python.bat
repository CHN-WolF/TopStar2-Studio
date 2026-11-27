@echo off
setlocal EnableExtensions
call :find
if defined PY goto have_py
call :install
call :find
if not defined PY (
  echo 没找到 Python，自动安装也没有成功。
  echo 请双击 程序 文件夹里的 python 安装包，勾选 Add python.exe to PATH，再点 Install Now。
  exit /b 1
)
:have_py
call :ensure_crypto
if errorlevel 1 exit /b 1
call :ensure_webview
if errorlevel 1 exit /b 1
:done
endlocal & set "PY=%PY%"
exit /b 0

:ensure_crypto
"%PY%" -c "import Crypto" >nul 2>nul
if not errorlevel 1 exit /b 0
set "WHL="
for /f "delims=" %%F in ('dir /b "%~dp0程序\pycryptodome-*.whl" 2^>nul') do (
  if not defined WHL set "WHL=%~dp0程序\%%F"
)
if defined WHL (
  echo 正在离线安装 pycryptodome 组件...
  "%PY%" -m pip install --no-index --find-links="%~dp0程序" pycryptodome
  if errorlevel 1 (
    echo 离线安装 pycryptodome 失败，正在尝试联网安装...
    "%PY%" -m pip install pycryptodome
  )
) else (
  echo 程序 文件夹里没有 pycryptodome 离线包，正在尝试联网安装...
  "%PY%" -m pip install pycryptodome
)
"%PY%" -c "import Crypto" >nul 2>nul
if errorlevel 1 (
  echo pycryptodome 安装没有成功。请手动运行：
  echo   "%PY%" -m pip install --no-index --find-links="%~dp0程序" pycryptodome
  exit /b 1
)
exit /b 0

:ensure_webview
"%PY%" -c "import webview" >nul 2>nul
if not errorlevel 1 exit /b 0
set "WV_WHL="
for /f "delims=" %%F in ('dir /b "%~dp0程序\pywebview-*.whl" 2^>nul') do (
  if not defined WV_WHL set "WV_WHL=%~dp0程序\%%F"
)
if defined WV_WHL (
  echo 正在离线安装 pywebview 界面组件...
  "%PY%" -m pip install --no-index --find-links="%~dp0程序" pywebview
  if errorlevel 1 (
    echo 离线安装 pywebview 失败，正在尝试联网安装...
    "%PY%" -m pip install pywebview
  )
) else (
  echo 程序 文件夹里没有 pywebview 离线包，正在尝试联网安装...
  "%PY%" -m pip install pywebview
)
"%PY%" -c "import webview" >nul 2>nul
if errorlevel 1 (
  echo pywebview 安装没有成功。请手动运行：
  echo   "%PY%" -m pip install --no-index --find-links="%~dp0程序" pywebview
  exit /b 1
)
exit /b 0

:find
set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python315\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python315\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Python\pythoncore-3.15-64\python.exe" set "PY=%LOCALAPPDATA%\Python\pythoncore-3.15-64\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe" set "PY=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Python\bin\python.exe" set "PY=%LOCALAPPDATA%\Python\bin\python.exe"
if not defined PY if exist "C:\Python315\python.exe" set "PY=C:\Python315\python.exe"
if not defined PY if exist "C:\Python314\python.exe" set "PY=C:\Python314\python.exe"
if not defined PY if exist "%ProgramFiles%\Python315\python.exe" set "PY=%ProgramFiles%\Python315\python.exe"
if not defined PY if exist "%ProgramFiles%\Python314\python.exe" set "PY=%ProgramFiles%\Python314\python.exe"
if defined PY exit /b 0
set "LAUNCHER="
for /f "delims=" %%E in ('where py 2^>nul') do (
  echo %%E | find /i "WindowsApps" >nul
  if errorlevel 1 if not defined LAUNCHER set "LAUNCHER=%%E"
)
if defined LAUNCHER (
  for /f "delims=" %%E in ('"%LAUNCHER%" -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PY=%%E"
)
if defined PY exit /b 0
for /f "delims=" %%E in ('where python 2^>nul') do (
  echo %%E | find /i "WindowsApps" >nul
  if errorlevel 1 if not defined PY set "PY=%%E"
)
exit /b 0

:install
set "SETUP="
for /f "delims=" %%F in ('dir /b /o-n "%~dp0程序\python-*-amd64.exe" 2^>nul') do (
  if not defined SETUP set "SETUP=%~dp0程序\%%F"
)
if not defined SETUP (
  echo 程序 文件夹里没有 python 安装包。
  exit /b 1
)
echo 没找到 Python，正在安装。请等安装窗口自己走完。
"%SETUP%" /passive InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_test=0 Include_launcher=1
if errorlevel 1 echo Python 安装没有完成。
exit /b 0
