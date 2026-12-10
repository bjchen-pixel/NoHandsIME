# Register or unregister the WhisperTyper TSF text service (one UAC prompt).
#   powershell -ExecutionPolicy Bypass -File register.ps1 build\WhisperTyperTip-1.4.0.dll
#   powershell -ExecutionPolicy Bypass -File register.ps1 build\WhisperTyperTip-1.4.0.dll -Unregister
#   -RemoveSpike also unregisters the 2026-12-08 feasibility DLLs in ..\tsf_spike\build
#   (they open pipes with the same names and must not stay registered beside this one).
#   -Previous <dll> unregisters an older build first (same prompt).
# Every version shares one CLSID: registering a new file points the service at it.
param([Parameter(Mandatory = $true)][string]$Dll, [switch]$Unregister, [switch]$RemoveSpike, [string]$Previous)
$ErrorActionPreference = 'Stop'
$path = (Resolve-Path $Dll).Path
$cmds = @()
if ($RemoveSpike) {
    foreach ($old in 'whispertyper_tip.dll', 'whispertyper_tip_speech.dll') {
        $p = Join-Path $PSScriptRoot "..\tsf_spike\build\$old"
        if (Test-Path $p) { $cmds += "/s /u `"$((Resolve-Path $p).Path)`"" }
    }
}
if ($Previous) { $cmds += "/s /u `"$((Resolve-Path $Previous).Path)`"" }
if ($Unregister) { $cmds += "/s /u `"$path`"" } else { $cmds += "/s `"$path`"" }
$log = Join-Path $env:TEMP "whispertyper-tsf-register.log"
$script = ($cmds | ForEach-Object {
    "`$p = Start-Process regsvr32.exe -ArgumentList '$_' -Wait -PassThru; Add-Content -Encoding utf8 '$log' ('regsvr32 $_ -> exit ' + `$p.ExitCode)"
}) -join '; '
Remove-Item $log -ErrorAction SilentlyContinue
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))  # no quoting surprises
$p = Start-Process powershell.exe -ArgumentList '-NoProfile', '-EncodedCommand', $encoded -Verb RunAs -Wait -PassThru
Get-Content $log -ErrorAction SilentlyContinue
exit $p.ExitCode
