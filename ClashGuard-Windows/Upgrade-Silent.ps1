param([switch]$BuildOnly,[switch]$Rollback,[string]$TaskName='ClashGuard-Windows-5min')
$ErrorActionPreference='Stop'
$dir=(Get-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'ClashGuard')).FullName
$exe=Join-Path $dir 'SilentLaunch.exe'
$backup=Join-Path $dir 'before-silent-task.xml'
foreach($file in 'ClashGuard.cjs','node.exe'){
 if(!(Test-Path -LiteralPath (Join-Path $dir $file) -PathType Leaf)){throw 'Missing ClashGuard installation'}
}
if(!$BuildOnly){
 if($TaskName -notmatch '^ClashGuard-[\w-]+$'){throw 'Unexpected task name'}
 $t=Get-ScheduledTask -TaskName $TaskName -TaskPath '\'
 if($t.State -ne 'Ready' -or @($t.Actions).Count -ne 1 -or $t.Actions.WorkingDirectory -ne $dir -or $t.Principal.RunLevel -eq 'Highest'){throw 'Check task state, principal and working directory'}
 if($Rollback){
  if($t.Actions.Execute -ne $exe){throw 'Task is not using SilentLaunch'}
  [xml]$xml=Get-Content -Raw -LiteralPath $backup
  $old=$xml.Task.Actions.Exec
  if($old.WorkingDirectory -ne $dir -or $old.Command -notlike '*\powershell.exe' -or $old.Arguments -notlike '*ClashGuard.cjs*'){throw 'Unexpected backup'}
  $action=New-ScheduledTaskAction -Execute $old.Command -WorkingDirectory $dir -Argument $old.Arguments
  Set-ScheduledTask -TaskName $TaskName -TaskPath '\' -Action $action
  return
 }
 if($t.Actions.Execute -eq $exe -and (Test-Path $exe)){Write-Output 'Already silent';return}
 if($t.Actions.Execute -notlike '*\powershell.exe' -or $t.Actions.Arguments -notlike '*ClashGuard.cjs*--apply*'){throw 'Unexpected task action'}
 if(!(Test-Path $backup)){Export-ScheduledTask -TaskName $TaskName -TaskPath '\' | Set-Content -LiteralPath $backup -Encoding Unicode}
}
$csc=@('Framework64','Framework') | ForEach-Object {Join-Path $env:windir "Microsoft.NET\$_\v4.0.30319\csc.exe"} | Where-Object {Test-Path $_} | Select-Object -First 1
if(!$csc){throw 'Missing .NET Framework C# compiler'}
& $csc /nologo /target:winexe /optimize+ "/out:$exe" (Join-Path $PSScriptRoot 'SilentLaunch.cs')
if($LASTEXITCODE){throw 'SilentLaunch build failed'}
$b=[IO.File]::ReadAllBytes($exe)
if([BitConverter]::ToUInt16($b,[BitConverter]::ToInt32($b,60)+92) -ne 2){throw 'Invalid executable subsystem'}
if(!$BuildOnly){
 $action=New-ScheduledTaskAction -Execute $exe -WorkingDirectory $dir
 Set-ScheduledTask -TaskName $TaskName -TaskPath '\' -Action $action
 Start-ScheduledTask -TaskName $TaskName -TaskPath '\'
}
