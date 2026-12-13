param([switch]$SkipTools)

$ErrorActionPreference = 'Stop'
$bin = Join-Path $HOME '.local\bin'
$launcher = Join-Path $bin 'hitomi.exe'
$venv = Join-Path $PSScriptRoot '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$source = Join-Path $venv 'Scripts\hitomi.exe'
if (Test-Path -LiteralPath $launcher) {
    if (!(Test-Path -LiteralPath $source) -or
        (Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $launcher).Hash) {
        throw "Another launcher already exists at $launcher"
    }
}
if (!(Test-Path -LiteralPath $python)) {
    python -m venv $venv
    if ($LASTEXITCODE) { throw 'Could not create the environment. Check Python 3.11 or newer.' }
}
& $python -m pip install --disable-pip-version-check --upgrade --upgrade-strategy eager -e $PSScriptRoot
if ($LASTEXITCODE) { throw 'Could not install the CLI.' }
if (!$SkipTools) {
    & (Join-Path $PSScriptRoot 'install-tools.ps1')
}
New-Item -ItemType Directory -Force -Path $bin | Out-Null
Copy-Item -LiteralPath $source -Destination $launcher
& $launcher --settings
if ($LASTEXITCODE) { throw 'Could not verify the installed command.' }
if (($env:Path -split ';').TrimEnd('\') -notcontains $bin) {
    $env:Path = "$bin;$env:Path"
    Write-Warning "Added $bin for this terminal. Add it to your user PATH for future terminals."
}
