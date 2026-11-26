[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)]
    [int] $Port = 3000,
    [switch] $SkipInstall
)

$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectDirectory
try {
    Get-Command npx.cmd -ErrorAction Stop | Out-Null
    $python = '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        if ($SkipInstall) {
            throw 'Create the environment by running this script without -SkipInstall.'
        }
        py -3 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python virtual environment.' }
    }
    if (-not $SkipInstall) {
        & $python -m pip install -r requirements-web.txt
        if ($LASTEXITCODE -ne 0) { throw 'Could not install the Python web dependencies.' }
    }
    Write-Host "Open http://127.0.0.1:$Port/ in Edge after the web server starts."
    Write-Host 'Use +16505550101 and read the test code in this terminal.'
    npx.cmd --yes firebase-tools@15.37.0 emulators:exec --only auth --project demo-dealwatch `
        "$python -m dealwatch serve --auth-emulator --port $Port"
    if ($LASTEXITCODE -ne 0) { throw 'The emulator or DealWatch exited with an error.' }
}
finally {
    Pop-Location
}
