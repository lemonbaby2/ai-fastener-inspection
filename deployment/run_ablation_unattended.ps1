# =============================================================================
#  run_ablation_unattended.ps1
#  Long-running wrapper for train_ablation.py.
#
#  Behaviour:
#    - Logs all stdout/stderr to logs\ablation_<timestamp>.log (live, flushed).
#    - If Python exits with a non-zero code (crash, OOM, segfault), waits 60 s
#      and re-launches. The .done markers in runs\ablation\ prevent re-training
#      finished runs, so each restart picks up where it left off.
#    - Exits cleanly when Python returns 0 (all runs completed successfully)
#      or when you Ctrl-C this wrapper.
#
#  Usage (from repo root):
#    .\run_ablation_unattended.ps1
#    .\run_ablation_unattended.ps1 -Patience 50 -Seeds "42,123,456"
#
#  Notes:
#    - Default patience is 50 (matches the RTX A5000 protocol used for the
#      existing 21 runs); --patience 25 in the underlying script is for sandbox.
#    - To monitor live progress while it runs:
#         Get-Content logs\ablation_<timestamp>.log -Wait -Tail 20
# =============================================================================

param(
    [int]    $Patience    = 50,
    [string] $Seeds       = "42,123,456",
    [int]    $Epochs      = 300,
    [int]    $Batch       = 16,
    [string] $Device      = "0",
    [int]    $MaxRestarts = 50,
    [int]    $RestartWaitSeconds = 60
)

$ErrorActionPreference = "Continue"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir    = Join-Path $ScriptDir "logs"
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir | Out-Null
}

$Stamp  = Get-Date -Format "yyyyMMdd_HHmmss"
$LogFile = Join-Path $LogDir "ablation_$Stamp.log"

"=" * 78 | Tee-Object -FilePath $LogFile -Append
"  Unattended ablation wrapper"                                | Tee-Object -FilePath $LogFile -Append
"  Started   : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"      | Tee-Object -FilePath $LogFile -Append
"  Log file  : $LogFile"                                       | Tee-Object -FilePath $LogFile -Append
"  Patience  : $Patience"                                      | Tee-Object -FilePath $LogFile -Append
"  Seeds     : $Seeds"                                         | Tee-Object -FilePath $LogFile -Append
"  Epochs    : $Epochs"                                        | Tee-Object -FilePath $LogFile -Append
"  Batch     : $Batch"                                         | Tee-Object -FilePath $LogFile -Append
"  Device    : $Device"                                        | Tee-Object -FilePath $LogFile -Append
"=" * 78 | Tee-Object -FilePath $LogFile -Append

$AttemptCount = 0
while ($AttemptCount -lt $MaxRestarts) {
    $AttemptCount++
    "" | Tee-Object -FilePath $LogFile -Append
    "[wrapper] Launch attempt #$AttemptCount at $(Get-Date -Format 'HH:mm:ss')" `
        | Tee-Object -FilePath $LogFile -Append

    # Run the trainer and stream both stdout and stderr to the log + console.
    & python -u "$ScriptDir\train_ablation.py" `
        --epochs   $Epochs `
        --batch    $Batch `
        --device   $Device `
        --patience $Patience `
        --seeds    $Seeds `
        2>&1 | Tee-Object -FilePath $LogFile -Append

    $exit = $LASTEXITCODE

    if ($exit -eq 0) {
        "" | Tee-Object -FilePath $LogFile -Append
        "[wrapper] Trainer exited cleanly (code 0). All runs complete." `
            | Tee-Object -FilePath $LogFile -Append
        break
    }

    "" | Tee-Object -FilePath $LogFile -Append
    "[wrapper] Trainer exited with code $exit. Waiting $RestartWaitSeconds s before restart..." `
        | Tee-Object -FilePath $LogFile -Append
    Start-Sleep -Seconds $RestartWaitSeconds
}

if ($AttemptCount -ge $MaxRestarts) {
    "[wrapper] Hit MaxRestarts ($MaxRestarts). Stopping wrapper." `
        | Tee-Object -FilePath $LogFile -Append
}

"[wrapper] Done at $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" `
    | Tee-Object -FilePath $LogFile -Append
