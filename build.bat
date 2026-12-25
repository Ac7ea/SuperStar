@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================
echo   打包 Spring-Superstar Windows 客户端
echo ============================================

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" -m pip show pyinstaller >nul 2>&1
if errorlevel 1 (
  echo [1/3] 安装 PyInstaller ...
  "%PY%" -m pip install pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple
  if errorlevel 1 "%PY%" -m pip install pyinstaller
)

echo [2/3] 打包中（第一次可能几分钟）...
"%PY%" -m PyInstaller --noconfirm --clean build.spec
if errorlevel 1 (
  echo.
  echo 打包失败，请看上面的报错
  pause
  exit /b 1
)

echo [3/3] 完成
echo 输出目录: dist\SuperStar\SuperStar.exe
echo 用户数据（config.ini / accounts.json / runs）会放在 exe 同级目录
pause
