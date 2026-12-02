@echo off
REM ============================================================
REM  Mursad + Digital Shadow - one-click launcher (Windows)
REM  Double-click this file. First run takes 1-3 minutes.
REM  Needs: Python 3.11+ only (the interface is pre-built).
REM ============================================================
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title Mursad + Digital Shadow
set "PORT=8000"
set "URL=http://localhost:%PORT%"

echo.
echo  ==========================================
echo     Mursad + Digital Shadow  (v1.0)
echo     Team Manarat Shiraa - Shiraa 2026
echo  ==========================================
echo.

REM ---- 0) Already running? just open the browser ----
netstat -ano 2>nul | findstr /R /C:":%PORT% .*LISTENING" >nul
if not errorlevel 1 (
  echo [i] Already running on %URL% - opening the browser.
  start "" "%URL%"
  timeout /t 3 >nul
  exit /b 0
)

REM ---- 1) Find Python 3.11+ (py launcher first, it avoids broken MSYS2 pythons) ----
set "PY="
for %%V in (3.13 3.12 3.11 3.14) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo [X] Python 3.11 or newer was not found.
  echo     Install it from https://www.python.org/downloads/
  echo     and tick "Add python.exe to PATH" during setup, then run this file again.
  start "" "https://www.python.org/downloads/"
  pause
  exit /b 1
)
echo [1/4] Python found: %PY%

REM ---- 2) Virtual environment ----
set "VPY=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%VPY%" (
  echo [2/4] Creating the virtual environment...
  %PY% -m venv "%~dp0backend\.venv"
  if errorlevel 1 (
    echo [X] Could not create the virtual environment.
    pause
    exit /b 1
  )
) else (
  echo [2/4] Virtual environment ready.
)

REM ---- 3) Packages (only the first time, or after requirements change) ----
fc /b "%~dp0backend\requirements.txt" "%~dp0backend\.venv\installed.txt" >nul 2>&1
if errorlevel 1 (
  echo [3/4] Installing packages - needs internet, about 1 minute...
  "%VPY%" -m pip install --disable-pip-version-check -q --retries 1 --timeout 15 -r "%~dp0backend\requirements.txt"
  if errorlevel 1 (
    REM No internet: if the packages are already there from an earlier run, keep going
    "%VPY%" -c "import fastapi, uvicorn, networkx, httpx, dotenv" >nul 2>&1
    if errorlevel 1 (
      echo.
      echo [X] Package install failed: no internet connection.
      echo     Connect to the internet ^(or turn off VPN/proxy^) and run this file again.
      pause
      exit /b 1
    )
    echo [!] No internet, but the packages are already installed. Continuing...
  ) else (
    copy /y "%~dp0backend\requirements.txt" "%~dp0backend\.venv\installed.txt" >nul
  )
) else (
  echo [3/4] Packages already installed.
)

REM ---- settings file ----
if not exist "%~dp0.env" copy "%~dp0.env.example" "%~dp0.env" >nul

REM ---- AI model: start Ollama automatically if it is installed ----
set "MODEL=qwen2.5:3b"
where ollama >nul 2>&1
if errorlevel 1 goto :ai_done
netstat -ano 2>nul | findstr /R /C:":11434 .*LISTENING" >nul
if errorlevel 1 (
  echo [i] Starting the local AI model ^(Ollama^)...
  start "" /min ollama serve
  timeout /t 4 /nobreak >nul
)
ollama list 2>nul | findstr /C:"%MODEL%" >nul
if errorlevel 1 (
  echo [i] Ollama is installed but %MODEL% is not downloaded. Run enable-ai.bat once to turn AI on.
  goto :ai_done
)
findstr /B /C:"LLM_PROVIDER=ollama" "%~dp0.env" >nul
if errorlevel 1 (
  echo [i] Turning the AI model on in .env ...
  powershell -NoProfile -Command "$p='%~dp0.env'; $t=Get-Content $p -Encoding UTF8; $t=$t -replace '^LLM_PROVIDER=.*','LLM_PROVIDER=ollama' -replace '^LLM_MODEL=.*','LLM_MODEL=%MODEL%'; [IO.File]::WriteAllLines($p, $t)"
)
echo [i] AI model ready: %MODEL%
:ai_done

REM ---- interface: pre-built in frontend\dist; build only if missing ----
if not exist "%~dp0frontend\dist\index.html" (
  where npm >nul 2>&1
  if errorlevel 1 (
    echo [!] frontend\dist is missing and Node.js is not installed.
    echo     Install Node.js 18+ from https://nodejs.org then run again.
    pause
    exit /b 1
  )
  echo [i] Building the interface once...
  pushd "%~dp0frontend"
  call npm install --no-audit --no-fund
  call npm run build
  popd
)

REM ---- 4) Start the server and open the browser ----
echo [4/4] Starting on %URL%
echo.
echo     Keep this window open while using the app.
echo     To stop: close this window or press Ctrl+C.
echo     The browser opens by itself when the app is ready.
echo.
REM Open the browser as soon as the server answers (not on a fixed timer)
start "" powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 120;$i++){ try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '%URL%/api/health' | Out-Null; break } catch { Start-Sleep -Milliseconds 700 } }; Start-Process '%URL%'"
cd /d "%~dp0backend"
"%VPY%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
echo.
echo [!] The server stopped. If you saw an error above, send a screenshot to the team.
pause
