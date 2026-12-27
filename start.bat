@echo off
rem Double-click to start AudioCurs on Windows.
cd /d "%~dp0"
where mise >nul 2>nul
if errorlevel 1 (
  echo mise is missing. Install it with:  winget install jdx.mise
  echo Then close this window and start again.
  pause
  exit /b 1
)
mise trust -q && mise install && mise x -- uv sync -q --no-dev && mise x -- uv run --no-dev audiocurs
if errorlevel 1 (
  echo AudioCurs stopped because of a problem. The message is above.
  pause
)
