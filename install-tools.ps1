$ErrorActionPreference = 'Stop'

function Get-ToolVersion([string]$Name) {
    $tool = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (!$tool) { return }
    $flag = if ($Name -eq 'node') { '--version' } else { '-version' }
    $output = & $tool.Source $flag
    if ($LASTEXITCODE -ne 0 -or !$output) {
        throw "Could not run $($tool.Source) $flag. Repair it or check your PATH."
    }
    return @($output)[0]
}

function Update-ToolPath {
    # Installers can change the registry without changing this PowerShell session.
    foreach ($scope in 'Machine', 'User') {
        $savedPath = [Environment]::GetEnvironmentVariable('Path', $scope)
        foreach ($entry in ($savedPath -split ';')) {
            if ($entry -and ($env:Path -split ';') -notcontains $entry) {
                $env:Path += ";$entry"
            }
        }
    }
}

function Install-MissingTools([string]$Package, [string[]]$Names) {
    $missing = @($Names | Where-Object { !(Get-ToolVersion $_) })
    if (!$missing) { return }

    $winget = Get-Command winget -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (!$winget) {
        throw "Missing $($missing -join ', '). Install Windows App Installer for WinGet or install $Package manually, then rerun .\install.ps1. Use -SkipTools to manage tools yourself."
    }
    Write-Host "Installing $Package for $($missing -join ', ')..."
    & $winget.Source install --id $Package --exact --source winget
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw "WinGet failed to install $Package (exit $code). Check its output and retry or use .\install.ps1 -SkipTools to manage tools yourself."
    }
    if ($missing | Where-Object { !(Get-Command $_ -CommandType Application -ErrorAction SilentlyContinue) }) {
        Update-ToolPath
    }
    foreach ($name in $Names) {
        if (!(Get-ToolVersion $name)) {
            throw "$name is still unavailable after installing $Package. Reopen PowerShell and rerun .\install.ps1. Use -SkipTools to manage tools yourself."
        }
    }
}

Install-MissingTools 'Gyan.FFmpeg' @('ffmpeg', 'ffprobe')
Install-MissingTools 'OpenJS.NodeJS.LTS' @('node')
$nodeVersion = Get-ToolVersion 'node'
if ($nodeVersion -notmatch '^v(\d+)\.' -or [int]$Matches[1] -lt 22) {
    Write-Warning "Found Node.js $nodeVersion. For JavaScript video sites, switch to Node.js 22 or newer."
}
