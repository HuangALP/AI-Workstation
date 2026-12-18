# User-scoped Atlas settings. Run from the reviewed repository, after staging Atlas.
[CmdletBinding()]
param(
    [switch]$Apply,
    [switch]$StartAtLogin,
    [string]$Python = "$HOME\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
)
$ErrorActionPreference='Stop'
$root=Join-Path $env:LOCALAPPDATA 'AgentAtlas'
$app=Join-Path $root 'app'
$settings=Join-Path $root 'tracking.json'
$example=Join-Path $PSScriptRoot 'tracking.example.json'
$entry=Join-Path $app 'start.py'
foreach($path in @($root,$app,$entry,(Join-Path $app 'autotrack.py'),$Python,$example)){
    $item=Get-Item -LiteralPath $path -Force
    if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Review linked path $path"}
}
$existing=Test-Path -LiteralPath $settings
$config=if($existing){$settings}else{$example}
& $Python -I -B -X utf8 -c "import sys,pathlib;sys.path.insert(0,sys.argv[1]);import autotrack;cfg=autotrack.config(pathlib.Path(sys.argv[2]));print('Tracking:',cfg.get('enabled',True),'Days:',cfg.get('days',30))" $app $config
if($LASTEXITCODE -ne 0){throw 'Check local configuration before proceeding.'}
if($existing){Write-Output 'KEEP tracking.json'}else{Write-Output 'NEW tracking.json'}
if(Test-Path -LiteralPath (Join-Path $root 'paused')){Write-Output 'Manual pause is set. Login will not resume Atlas.'}
if($StartAtLogin){
    $startup=[Environment]::GetFolderPath([Environment+SpecialFolder]::Startup)
    $pythonw=Join-Path (Split-Path -Parent $Python) 'pythonw.exe'
    if(!(Test-Path -LiteralPath $pythonw -PathType Leaf)){throw 'Missing pythonw.exe'}
    if(!$startup -or !(Test-Path -LiteralPath $startup -PathType Container)){throw 'Startup folder unavailable'}
    $path=Join-Path $startup 'Atlas project monitor.lnk'
    $arguments="-I -B -X utf8 ""$entry"" --login"
    $shell=New-Object -ComObject WScript.Shell
    $link=$shell.CreateShortcut($path)
    $newLink=!(Test-Path -LiteralPath $path)
    if($newLink){
        Write-Output 'NEW Atlas login shortcut (current user)'
    }elseif($link.TargetPath -ne $pythonw -or $link.Arguments -ne $arguments -or $link.WorkingDirectory -ne $app){
        throw 'Existing shortcut points to a different installation. Review it first.'
    }else{Write-Output 'KEEP Atlas login shortcut'}
}
if(!$Apply){Write-Output 'Preview only. No changes made.';return}
if(!$existing){[IO.File]::Copy($example,$settings,$false)}
if($StartAtLogin -and $newLink){
    $link.TargetPath=$pythonw
    $link.Arguments=$arguments
    $link.WorkingDirectory=$app
    $link.Description='Start Atlas for this user unless manually paused.'
    if(Test-Path -LiteralPath $path){throw 'Shortcut appeared during setup.'}
    $link.Save()
    $verify=$shell.CreateShortcut($path)
    if($verify.TargetPath -ne $pythonw -or $verify.Arguments -ne $arguments -or $verify.WorkingDirectory -ne $app){
        throw 'Shortcut check failed'
    }
}
Write-Output 'Settings checked. No service was launched.'
