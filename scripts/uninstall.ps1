<#
.SYNOPSIS
  Removes VoiceGui for the current user on Windows. Voices, speech and logs in %LOCALAPPDATA%\VoiceGui\data
  are kept, and so are the models in the Hugging Face cache.
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$base = Join-Path $env:LOCALAPPDATA 'VoiceGui'
if (Get-Process -Name voicegui -ErrorAction SilentlyContinue) {
    throw 'VoiceGui is running. Close it and run the uninstaller again.'
}

Remove-Item -Force -ErrorAction SilentlyContinue -Path (Join-Path ([Environment]::GetFolderPath('Programs')) 'VoiceGui.lnk')
Remove-Item -Force -Recurse -ErrorAction SilentlyContinue -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\VoiceGui'
Remove-Item -Force -Recurse -ErrorAction SilentlyContinue -Path (Join-Path $base 'app')
Remove-Item -Force -ErrorAction SilentlyContinue -Path (Join-Path $base 'voicegui.exe'), (Join-Path $base 'uninstall.ps1')

Write-Host "VoiceGui uninstalled. Your data was kept in $(Join-Path $base 'data')."
