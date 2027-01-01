@echo off
cd /d %~dp0
if not exist ".\.venv\Scripts\python.exe" (
  echo Missing .venv\Scripts\python.exe - run setup first
  pause
  exit /b 1
)
rem GenJab web page for phones/laptops on the home network.
rem Close this window to stop the server.
title GenJab Web
".venv\Scripts\python.exe" web_app.py --lan %*
pause
