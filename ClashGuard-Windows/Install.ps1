# Run in Windows PowerShell as the signed-in user.
param([string]$NodePath, [switch]$Apply)
$ErrorActionPreference='Stop'
$dest=Join-Path $env:LOCALAPPDATA 'ClashGuard'
$name='ClashGuard-Windows-5min'
if (!$NodePath) { $NodePath=(Get-Command node.exe -CommandType Application).Source }
$NodePath=(Resolve-Path -LiteralPath $NodePath).Path
if ((Split-Path $NodePath -Leaf) -ne 'node.exe') {throw 'Pass the path to node.exe'}
& $NodePath (Join-Path $PSScriptRoot 'profile.cjs')
if ($LASTEXITCODE) { throw 'Profile check failed' }
if ((Test-Path $dest) -or (Get-ScheduledTask | Where-Object TaskName -Like 'ClashGuard*')) {throw 'Existing installation or task. Do not overwrite.'}
if (!$Apply) { Write-Output 'Preflight only. Use -Apply to install.'; return }
New-Item -ItemType Directory -Path $dest | Out-Null
foreach($f in 'ClashGuard.cjs','ClashGuard.rules.js','profile.cjs','Uninstall.ps1'){
 Copy-Item -LiteralPath (Join-Path $PSScriptRoot $f) -Destination $dest
}
Copy-Item -LiteralPath $NodePath -Destination $dest
Get-ChildItem -LiteralPath (Split-Path $NodePath) -Filter '*.dll' -File | Where-Object Name -Match '^(vcruntime|msvcp|concrt|vccorlib)140.*\.dll$' | Copy-Item -Destination $dest
$exe=Join-Path $dest 'node.exe'
& $exe (Join-Path $dest 'profile.cjs') --bind
if ($LASTEXITCODE) { throw 'Binding failed' }
$guard=Join-Path $dest 'ClashGuard.cjs'
$check=& $exe $guard --verify
$check
if ($LASTEXITCODE -or !($check -match 'verified selector') -or ($check -match 'custom script|binding changed')) {throw 'Check Rule mode, proxy group and named pipe'}
$action=New-ScheduledTaskAction -Execute "$env:windir\System32\WindowsPowerShell\v1.0\powershell.exe" -WorkingDirectory $dest -Argument '-NoProfile -NonInteractive -WindowStyle Hidden -Command "& ''.\node.exe'' ''.\ClashGuard.cjs'' --apply; exit $LASTEXITCODE"'
$user=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$login=New-ScheduledTaskTrigger -AtLogOn -User $user
$login.Delay='PT1M'
$repeat=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
$options=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -MultipleInstances IgnoreNew -StartWhenAvailable -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 1)
$principal=New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($login,$repeat) -Settings $options -Principal $principal
& $exe $guard --verify --apply
if ($LASTEXITCODE) {throw 'Check rules and task before continuing'}
Start-ScheduledTask -TaskName $name
