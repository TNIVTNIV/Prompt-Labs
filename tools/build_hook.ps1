#requires -Version 7.2
param([Parameter(Mandatory)][string]$Python)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$work=Get-Item -LiteralPath $env:TEMP
if($work.Name -notmatch '^run-[0-9a-f]{32}$' -or $work.Parent.Name -ne 'prompt-lab'){throw 'Run tools/build.py'}
$hostfile=Join-Path $root 'runtime\Prompt-Labs-Hook-Public-v1.exe'
if(Test-Path -LiteralPath $hostfile){throw 'Published handler is immutable'}
$prev=$env:PYINSTALLER_CONFIG_DIR
try{
 $env:PYINSTALLER_CONFIG_DIR=Join-Path $env:TEMP 'hook-cache'
 $src=Join-Path $root 'src'
 & $Python -I -B -X utf8 -m PyInstaller --onefile --console --hide-console hide-early --log-level WARN --noupx --name Prompt-Labs-Hook-Public-v1 --distpath (Join-Path $env:TEMP 'hook-dist') --workpath (Join-Path $env:TEMP 'hook-build') --specpath $env:TEMP --paths $src (Join-Path $src 'hookhost.py')
 if($LASTEXITCODE -ne 0){throw 'hook build'}
 [IO.Directory]::CreateDirectory((Split-Path $hostfile)) | Out-Null
 [IO.File]::Copy((Join-Path $env:TEMP 'hook-dist\Prompt-Labs-Hook-Public-v1.exe'),$hostfile,$false)
 $pin=(Get-FileHash -LiteralPath $hostfile).Hash.ToLowerInvariant()
 [IO.File]::WriteAllText((Join-Path $src 'host_pin.py'),('PIN="'+$pin+'"'))
 $pin
}finally{$env:PYINSTALLER_CONFIG_DIR=$prev}
