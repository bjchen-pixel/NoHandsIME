# Register or unregister a spike DLL with regsvr32 (asks for administrator rights via UAC).
#   powershell -File register.ps1 build\whispertyper_tip.dll
#   powershell -File register.ps1 build\whispertyper_tip.dll -Unregister
param([Parameter(Mandatory = $true)][string]$Dll, [switch]$Unregister)
$path = (Resolve-Path $Dll).Path
$regArgs = @('/s')
if ($Unregister) { $regArgs += '/u' }
$regArgs += "`"$path`""
$p = Start-Process regsvr32.exe -ArgumentList $regArgs -Verb RunAs -Wait -PassThru
"regsvr32 $($regArgs -join ' ') -> exit $($p.ExitCode)"
exit $p.ExitCode
