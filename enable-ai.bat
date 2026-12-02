@echo off
REM ============================================================
REM  Enable the local AI model (Ollama + qwen2.5:3b) - optional
REM  Without it the app still works with ready-made templates.
REM ============================================================
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "MODEL=qwen2.5:3b"

where ollama >nul 2>&1
if errorlevel 1 (
  echo [X] Ollama is not installed.
  echo     1. Download and install it from https://ollama.com/download
  echo     2. Run this file again.
  start "" "https://ollama.com/download"
  pause
  exit /b 1
)

echo [1/3] Downloading the model %MODEL% (about 2 GB, first time only)...
ollama pull %MODEL%
if errorlevel 1 (
  echo [X] Download failed. Make sure Ollama is running and you are online.
  pause
  exit /b 1
)

echo [2/3] Turning the model on in .env ...
if not exist ".env" copy ".env.example" ".env" >nul
powershell -NoProfile -Command "$p='.env'; $t=Get-Content $p -Encoding UTF8; $t=$t -replace '^LLM_PROVIDER=.*','LLM_PROVIDER=ollama' -replace '^LLM_MODEL=.*','LLM_MODEL=%MODEL%'; [IO.File]::WriteAllLines((Resolve-Path $p), $t)"

echo [3/3] Done. Close the run.bat window (if open) and start run.bat again.
echo       To turn the model off: edit .env and set LLM_PROVIDER=none
pause
