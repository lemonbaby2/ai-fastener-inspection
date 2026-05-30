@echo off
REM ============================================================================
REM  run_ablation_unattended.bat
REM  CMD-friendly long-running wrapper for train_ablation.py.
REM
REM  Behaviour:
REM    - Logs all stdout/stderr to logs\ablation_<timestamp>.log.
REM    - If python.exe exits with a non-zero code (crash, OOM, segfault), waits
REM      60 s and re-launches. The .done markers in runs\ablation\ prevent
REM      re-training finished runs, so each restart picks up where it left off.
REM    - Exits cleanly when python returns 0 (all runs completed) or after the
REM      configured max restart attempts.
REM
REM  Usage (from the repo root):
REM    run_ablation_unattended.bat
REM
REM  To monitor live progress from a second CMD window:
REM    powershell -NoProfile -Command "Get-Content logs\<logfile>.log -Wait -Tail 30"
REM
REM  To override defaults, edit the SET lines below or pass through env vars.
REM ============================================================================

setlocal EnableDelayedExpansion

REM ── Defaults (override here if needed) ──────────────────────────────────────
set "PATIENCE=50"
set "SEEDS=42,123,456"
set "EPOCHS=300"
set "BATCH=16"
set "DEVICE=0"
set "MAX_RESTARTS=50"
set "WAIT_SECONDS=60"

REM ── Working directory: where this .bat lives ────────────────────────────────
cd /d "%~dp0"

REM ── Ensure logs directory ──────────────────────────────────────────────────
if not exist logs mkdir logs

REM ── Timestamp via PowerShell (locale-independent: yyyyMMdd_HHmmss) ─────────
for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "STAMP=%%I"
set "LOG=logs\ablation_%STAMP%.log"

echo ============================================================================ >> "%LOG%"
echo   Unattended ablation wrapper (CMD)                                          >> "%LOG%"
echo   Started   : %date% %time%                                                  >> "%LOG%"
echo   Log file  : %LOG%                                                          >> "%LOG%"
echo   Patience  : %PATIENCE%                                                     >> "%LOG%"
echo   Seeds     : %SEEDS%                                                        >> "%LOG%"
echo   Epochs    : %EPOCHS%                                                       >> "%LOG%"
echo   Batch     : %BATCH%                                                        >> "%LOG%"
echo   Device    : %DEVICE%                                                       >> "%LOG%"
echo ============================================================================ >> "%LOG%"

set /a ATTEMPT=0
:LOOP
set /a ATTEMPT+=1
if !ATTEMPT! gtr %MAX_RESTARTS% goto :MAXREACHED

echo. >> "%LOG%"
echo [wrapper] Launch attempt #!ATTEMPT! at %time% >> "%LOG%"
echo [wrapper] Launch attempt #!ATTEMPT! at %time%

python -u train_ablation.py --epochs %EPOCHS% --batch %BATCH% --device %DEVICE% --patience %PATIENCE% --seeds %SEEDS% >> "%LOG%" 2>&1

set "EXITCODE=!ERRORLEVEL!"

if !EXITCODE! equ 0 (
    echo. >> "%LOG%"
    echo [wrapper] Trainer exited cleanly ^(code 0^). All runs complete. >> "%LOG%"
    echo [wrapper] Trainer exited cleanly. All runs complete.
    goto :DONE
)

echo. >> "%LOG%"
echo [wrapper] Trainer exited with code !EXITCODE!. Waiting %WAIT_SECONDS% s... >> "%LOG%"
echo [wrapper] Trainer exited with code !EXITCODE!. Waiting %WAIT_SECONDS% s before restart...
timeout /t %WAIT_SECONDS% /nobreak >nul
goto :LOOP

:MAXREACHED
echo [wrapper] Hit MAX_RESTARTS (%MAX_RESTARTS%). Stopping. >> "%LOG%"

:DONE
echo [wrapper] Done at %date% %time% >> "%LOG%"
echo [wrapper] Done at %date% %time%
endlocal
