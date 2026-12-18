$ErrorActionPreference='Stop'
$dest=Join-Path $env:LOCALAPPDATA 'ClashGuard'
$name='ClashGuard-Windows-5min'
$ids=Get-Content -LiteralPath (Join-Path $dest 'binding.json') -Raw | ConvertFrom-Json
if ($ids.script -notmatch '^[\w-]+$') {throw 'Invalid binding'}
$t=Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
if ($t) {
 if ($t.Actions.WorkingDirectory -ne $dest) {throw 'Unexpected task'}
 Disable-ScheduledTask -TaskName $name | Out-Null
 if ((Get-ScheduledTask -TaskName $name).State -eq 'Running') {throw 'Wait for task completion, then retry'}
 Unregister-ScheduledTask -TaskName $name -Confirm:$false
}
$file=Join-Path $env:APPDATA ('io.github.clash-verge-rev.clash-verge-rev\profiles\'+$ids.script+'.js')
if ((Get-FileHash $file).Hash -eq (Get-FileHash (Join-Path $dest 'ClashGuard.rules.js')).Hash){
 Copy-Item -LiteralPath (Join-Path $dest 'original.bak') -Destination $file -Force
}else{ Write-Warning 'Script changed or already restored. Preserved.' }
Write-Output 'Reload the subscription in Verge. Backup and local files retained.'
