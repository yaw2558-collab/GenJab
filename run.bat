@echo off
cd /d %~dp0
if not exist ".\.venv\Scripts\pythonw.exe" (
  echo Missing .venv\Scripts\pythonw.exe - run setup first
  pause
  exit /b 1
)
rem Launch GUI without console window; batch exits immediately.
rem If the app fails at startup, details go to error.log
rem Dual-GPU split (explicit — works even if auto-detect is off)
set GENJAB_BACKEND=diffusion=vulkan0,te=vulkan1
if not defined GENJAB_LLAMA_SERVER if exist "%~dp0runtime\llama-vulkan\llama-server.exe" set "GENJAB_LLAMA_SERVER=%~dp0runtime\llama-vulkan\llama-server.exe"
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py"
