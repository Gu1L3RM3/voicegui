<#
.SYNOPSIS
  End-to-end test of the Windows release package, as a user would run it (CI runner, no GPU or microphone).

  1. install.ps1 from the extracted package (real uv, CUDA torch, both models);
  2. the installed engine, real adapters: worker env, models and transcription ready (scripts/smoke_engine.py --real);
  3. the worker environment imports torch (CUDA build) and qwen_tts;
  4. the installed app starts the installed engine, and killing the app ends the engine too (Job Object);
  5. uninstall.ps1 removes the app and keeps the data.

  scripts/ci/test-windows-install.ps1 -Package <extracted package dir>
#>
param([Parameter(Mandatory)][string]$Package)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$base = Join-Path $env:LOCALAPPDATA 'VoiceGui'
$engine = Join-Path $base 'app\engine'
$enginePython = Join-Path $engine '.venv\Scripts\python.exe'
$workerPython = Join-Path $engine 'workers\qwen\.venv\Scripts\python.exe'
$exe = Join-Path $base 'voicegui.exe'

function Step([string]$Text) { Write-Host "`n=== $Text" -ForegroundColor Cyan }
function Assert([bool]$Condition, [string]$Message) { if (-not $Condition) { throw "FAILED: $Message" } }
function Run([string]$What, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "FAILED: $What (exit code $LASTEXITCODE)" }
}
function Engine-Processes {
    # The engine and its worker: the venv launchers live in the app folder; the interpreters they start
    # (uv's Python) carry `-m voicegui` or a path inside the app folder on their command line.
    @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object {
            ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($base, 'OrdinalIgnoreCase')) -or
            ($_.CommandLine -and ($_.CommandLine -like '*-m voicegui*' -or $_.CommandLine -like "*$base*"))
        })
}

Step 'Install'
& (Join-Path $Package 'scripts\install.ps1')
Assert (Test-Path $exe) 'voicegui.exe installed'
Assert (Test-Path $enginePython) 'engine venv created'
Assert (Test-Path $workerPython) 'worker venv created'
Assert (Test-Path (Join-Path ([Environment]::GetFolderPath('Programs')) 'VoiceGui.lnk')) 'Start menu shortcut'
$entry = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\VoiceGui'
Assert ($entry.DisplayVersion -eq (Get-Content (Join-Path $Package 'VERSION') -Raw).Trim()) 'Installed apps entry with the version'
Assert (-not (Get-ChildItem $base -Force -Filter '.i*' -Directory)) 'no staging folder left behind'

Step 'Worker environment'
Run 'torch and qwen_tts import' {
    & $workerPython -c "import torch, qwen_tts; print('torch', torch.__version__, 'cuda build', torch.version.cuda); assert torch.version.cuda, 'CPU-only torch'"
}

Step 'Installed engine (real adapters)'
Run 'engine smoke test' { & $enginePython (Join-Path $repo 'scripts\smoke_engine.py') $enginePython --real }

Step 'App starts the engine; killing the app ends it (Job Object)'
$app = Start-Process -FilePath $exe -PassThru
$deadline = (Get-Date).AddSeconds(90)
while (@(Engine-Processes).Count -eq 0 -and (Get-Date) -lt $deadline -and -not $app.HasExited) { Start-Sleep -Seconds 1 }
Assert (-not $app.HasExited) "the app is still running (exit code: $(if ($app.HasExited) { $app.ExitCode }))"
$running = @(Engine-Processes)
Assert ($running.Count -gt 0) 'the app started the engine'
$running | ForEach-Object { Write-Host "  engine process $($_.ProcessId): $($_.ExecutablePath)" }
Start-Sleep -Seconds 5  # let the engine finish starting (it may spawn nothing else, but must stay up)
Assert (@(Engine-Processes).Count -gt 0) 'the engine stays up'
# A crash, not a polite exit: the job handle closes with the process and the system ends the engine.
Stop-Process -Id $app.Id -Force
$deadline = (Get-Date).AddSeconds(15)
while (@(Engine-Processes).Count -gt 0 -and (Get-Date) -lt $deadline) { Start-Sleep -Milliseconds 500 }
$left = @(Engine-Processes)
if ($left.Count -gt 0) {
    $left | ForEach-Object { Write-Host "  still running $($_.ProcessId): $($_.CommandLine)" }
    throw 'FAILED: engine processes left after the app was killed'
}
Write-Host '  no engine process left'

Step 'Uninstall'
New-Item -ItemType File -Force -Path (Join-Path $base 'data\keep.txt') | Out-Null
& (Join-Path $base 'uninstall.ps1')
Assert (-not (Test-Path $exe)) 'voicegui.exe removed'
Assert (-not (Test-Path (Join-Path $base 'app'))) 'app removed'
Assert (-not (Test-Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\VoiceGui')) 'Installed apps entry removed'
Assert (Test-Path (Join-Path $base 'data\keep.txt')) 'data kept'

Write-Host "`nWindows install test: ok" -ForegroundColor Green
