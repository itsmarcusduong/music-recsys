@echo off
rem One-click web demo for Windows: double-click this file.
rem First run: creates .venv and installs the package (needs internet, a few minutes).
rem Later runs reuse .venv and reinstall only when pyproject.toml changes.
rem Extra arguments go to scripts\demo.py, e.g.  start_demo.bat --model models\knn30d.npz
setlocal
cd /d "%~dp0"
title music-recsys demo

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Python 3.10 or newer was not found.
  echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  goto :fail
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating the virtual environment .venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)
set "VPY=.venv\Scripts\python.exe"

fc /b pyproject.toml .venv\installed-pyproject.toml >nul 2>nul
if errorlevel 1 (
  echo [2/3] Installing the package and its web dependencies ...
  "%VPY%" -m pip install --disable-pip-version-check -q -e ".[serve]"
  if errorlevel 1 goto :fail
  copy /y pyproject.toml .venv\installed-pyproject.toml >nul
) else (
  echo [2/3] Dependencies already installed.
)

echo [3/3] Starting the demo. The browser opens by itself; close this window to stop.
"%VPY%" scripts\demo.py %*
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
echo The demo did not start. Read the messages above.
pause
exit /b 1
