@echo off
REM ============================================================
REM  Evaluate the AI explanations (15 cases x 2 runs)
REM  Double-click. Result opens in the browser (tab: AI evaluation).
REM  Easier: open http://localhost:8000/#eval and press the run button.
REM ============================================================
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "VPY=%~dp0backend\.venv\Scripts\python.exe"

if not exist "%VPY%" (
  echo [X] Run run.bat once first, so it prepares the environment.
  pause
  exit /b 1
)

where ollama >nul 2>&1
if errorlevel 1 (
  echo [X] Ollama is not installed. Run enable-ai.bat first.
  pause
  exit /b 1
)

echo [1/3] Starting Ollama...
start "" /min ollama serve
timeout /t 4 /nobreak >nul

echo [2/3] Running the evaluation. This takes about 5-15 minutes, keep this window open...
cd backend
"%VPY%" ..\tools\eval_ai.py
cd ..

netstat -ano 2>nul | findstr /R /C:":8000 .*LISTENING" >nul
if not errorlevel 1 (
  echo [3/3] Done. Opening the results in the app...
  start "" "http://localhost:8000/#eval"
) else if exist "tools\eval_results.html" (
  echo [3/3] Done. Opening the report. Run run.bat to see it inside the app too.
  start "" "%~dp0tools\eval_results.html"
) else (
  echo [X] No report was produced. Read the messages above.
)
pause
