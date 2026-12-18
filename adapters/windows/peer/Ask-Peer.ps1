param([Parameter(Mandatory)][ValidateSet('DeepSeek','Codex','Antigravity')]$Peer,
[Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$Question)
$ErrorActionPreference='Stop'
$OutputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=$OutputEncoding
if ($env:ATLAS_PEER_CHILD) { throw 'Nested consultation blocked' }
$env:ATLAS_PEER_CHILD='1'
$work=New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ("peer-"+[guid]::NewGuid()))
Push-Location -LiteralPath $work.FullName
try {
 $msg="Text-only consultation. No tools, files, changes or further delegation. Answer the following request directly:
$Question"
 switch ($Peer) {
 'DeepSeek' {
  $cli="$env:LOCALAPPDATA\Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd"
  $reply=$msg | & $cli --profile headless --patch "$PSScriptRoot\harness-login.yml" --permission-mode read-only - 2>$null
 }
 'Codex' {
  $reply=& "$HOME\.gemini\config\skills\ask-codex\Ask-Codex.ps1" -Prompt $msg -WorkingDirectory $work.FullName 2>$null
 }
 'Antigravity' {
  $reply=& "$env:LOCALAPPDATA\agy\bin\agy.exe" -p $msg
 }
 }
 if ($LASTEXITCODE -ne 0 -or !$reply -or "$reply" -match 'jetski: no output produced') {throw "$Peer consultation failed (exit $LASTEXITCODE). Check CLI login and permissions."}
 $reply
} finally {
 Pop-Location
 if (!(Get-ChildItem -LiteralPath $work.FullName -Force)) {Remove-Item -LiteralPath $work.FullName}
}
