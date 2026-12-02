<#
.SYNOPSIS
  Installs VoiceGui for the current user on Windows, from a release package.

.DESCRIPTION
  The package carries the app (bin\voicegui.exe) and the engine source. This script installs uv and ffmpeg
  if they are missing (through winget), creates both Python environments, downloads the models (about 3 GB
  in all, once) and adds VoiceGui to the Start menu and to "Installed apps".

  App:   %LOCALAPPDATA%\VoiceGui (voicegui.exe and app\engine)
  Data:  %LOCALAPPDATA%\VoiceGui\data (kept when uninstalling)
#>
[CmdletBinding()]
param(
    # Skips the voice model download (about 2.5 GB), e.g. when it is already in the Hugging Face cache.
    [switch]$SkipModelDownload
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$root = Split-Path -Parent $PSScriptRoot
$base = Join-Path $env:LOCALAPPDATA 'VoiceGui'
$appDir = Join-Path $base 'app'
$dataDir = Join-Path $base 'data'
$exe = Join-Path $base 'voicegui.exe'
$voiceModel = 'Qwen/Qwen3-TTS-12Hz-0.6B-Base'
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'VoiceGui.lnk'
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\VoiceGui'

function Invoke-Checked {
    param([string]$What, [scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)." }
}

function Update-Path {
    # winget changes PATH in the registry; this session must see the new entries too. They are appended:
    # entries that only exist in this session (a portable uv, for instance) must not be lost.
    $current = @($env:Path -split ';' | Where-Object { $_ })
    $registry = @(
        [Environment]::GetEnvironmentVariable('Path', 'Machine'),
        [Environment]::GetEnvironmentVariable('Path', 'User')
    ) -join ';'
    $added = @($registry -split ';' | Where-Object { $_ -and $current -notcontains $_ })
    $env:Path = (@($current) + $added) -join ';'
}

function Install-Tool {
    param([string]$Command, [string]$WingetId, [switch]$Required)
    if (Get-Command $Command -ErrorAction SilentlyContinue) { return }
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Installing $Command ($WingetId) with winget..."
        winget install --id $WingetId --exact --silent --accept-source-agreements --accept-package-agreements | Out-Host
        Update-Path
    }
    if (Get-Command $Command -ErrorAction SilentlyContinue) { return }
    $message = "$Command was not found. Install it with: winget install $WingetId"
    if ($Required) { throw $message }
    Write-Warning $message
}

$binary = Join-Path $root 'bin\voicegui.exe'
if (-not (Test-Path $binary)) { throw "Package incomplete: $binary not found." }
if (Get-Process -Name voicegui -ErrorAction SilentlyContinue) {
    throw 'VoiceGui is running. Close it and run the installer again.'
}

Install-Tool -Command uv -WingetId astral-sh.uv -Required
Install-Tool -Command ffmpeg -WingetId Gyan.FFmpeg

New-Item -ItemType Directory -Force -Path $base, $dataDir | Out-Null
# Short name: torch paths inside the venv are deep and Windows paths have a length limit.
$stage = Join-Path $base ('.i' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$oldApp = Join-Path $base ('.app.old.' + $PID)
try {
    New-Item -ItemType Directory -Path (Join-Path $stage 'app') | Out-Null
    Copy-Item -Recurse -Path (Join-Path $root 'engine') -Destination (Join-Path $stage 'app\engine')
    Get-ChildItem -Path (Join-Path $stage 'app\engine') -Recurse -Directory -Force |
        Where-Object { $_.Name -in '.venv', '__pycache__', '.pytest_cache' } |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

    Push-Location (Join-Path $stage 'app\engine')
    try {
        Write-Host 'Preparing the engine environment...'
        # The venv moves together with the app; the package must not keep the temporary path.
        Invoke-Checked 'Engine setup' { uv sync --frozen --no-dev --no-editable }
        Write-Host 'Preparing the voice worker (downloads PyTorch with CUDA, a few GB)...'
        Invoke-Checked 'Worker setup' { uv sync --frozen --no-dev --project workers/qwen }
        Write-Host 'Downloading the transcription model...'
        Invoke-Checked 'Transcription model download' { .\.venv\Scripts\python.exe -m voicegui.adapters.transcribe.download }
        if (-not $SkipModelDownload) {
            Write-Host "Downloading the voice model ($voiceModel, about 2.5 GB)..."
            Invoke-Checked 'Voice model download' { uv run --frozen --no-dev --project workers/qwen hf download $voiceModel | Out-Null }
        }
    }
    finally {
        Pop-Location
    }

    Copy-Item -Force -Path $binary -Destination $exe
    Copy-Item -Force -Path (Join-Path $PSScriptRoot 'uninstall.ps1') -Destination (Join-Path $base 'uninstall.ps1')

    if (Test-Path $appDir) { Move-Item -Path $appDir -Destination $oldApp }
    try {
        Move-Item -Path (Join-Path $stage 'app') -Destination $appDir
    }
    catch {
        if (Test-Path $oldApp) { Move-Item -Path $oldApp -Destination $appDir }
        throw
    }
    if (Test-Path $oldApp) { Remove-Item -Recurse -Force $oldApp }
}
finally {
    if (Test-Path $stage) { Remove-Item -Recurse -Force $stage -ErrorAction SilentlyContinue }
}

$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($shortcut)
$link.TargetPath = $exe
$link.WorkingDirectory = $base
$link.IconLocation = "$exe,0"
$link.Description = 'Local voice cloning studio'
$link.Save()

$versionFile = Join-Path $root 'VERSION'
$version = if (Test-Path $versionFile) { (Get-Content $versionFile -Raw).Trim() } else { '' }
New-Item -Path $uninstallKey -Force | Out-Null
$uninstall = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $base 'uninstall.ps1')`""
$values = @{
    DisplayName     = 'VoiceGui'
    DisplayVersion  = $version
    Publisher       = 'VoiceGui'
    DisplayIcon     = "$exe,0"
    InstallLocation = $base
    UninstallString = $uninstall
}
foreach ($name in $values.Keys) { Set-ItemProperty -Path $uninstallKey -Name $name -Value $values[$name] }
Set-ItemProperty -Path $uninstallKey -Name NoModify -Value 1 -Type DWord
Set-ItemProperty -Path $uninstallKey -Name NoRepair -Value 1 -Type DWord

Write-Host ''
Write-Host "VoiceGui installed. Open it from the Start menu or run $exe."
