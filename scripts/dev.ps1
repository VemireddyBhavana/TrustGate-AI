param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Setup', 'Backend', 'Frontend', 'VideoWorker', 'DatabaseStart', 'DatabaseStop', 'TestBackend', 'TestDatabase', 'TestFrontend', 'Lint', 'Build', 'Check')]
    [string] $Action,
    [string] $MongodPath
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $projectRoot 'backend'
$frontendDir = Join-Path $projectRoot 'frontend'
$backendPython = Join-Path $backendDir '.venv\Scripts\python.exe'
$defaultAuthDirectory = Join-Path $projectRoot '.local\auth-current'
if ([string]::IsNullOrWhiteSpace($env:TRUSTGATE_AUTH_DIR)) {
    $env:TRUSTGATE_AUTH_DIR = $defaultAuthDirectory
}
$portableRuntime = Join-Path $projectRoot '.local\runtime'
$env:UV_CACHE_DIR = Join-Path $projectRoot '.local\uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $projectRoot '.local\python'
$env:UV_PYTHON_BIN_DIR = Join-Path $projectRoot '.local\python-bin'
$env:npm_config_cache = Join-Path $projectRoot '.local\npm-cache'

function Invoke-Tool([string] $Executable, [string[]] $Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE." }
}

function Use-Node24 {
    if (Test-Path -LiteralPath $portableRuntime) {
        $portableNode = Get-ChildItem -LiteralPath $portableRuntime -Directory -Filter 'node-v24.*' |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'node.exe') } |
            Sort-Object Name -Descending | Select-Object -First 1
        if ($portableNode) { $env:Path = "$($portableNode.FullName);$env:Path" }
    }
    if (!(Get-Command node -ErrorAction SilentlyContinue) -or (node --version) -notmatch '^v24\.') {
        throw 'Node.js 24 is required. See docs/DEVELOPMENT_SETUP.md for the portable installation.'
    }
}

function Require-Venv {
    if (!(Test-Path -LiteralPath $backendPython)) { throw 'Run scripts\dev.ps1 Setup first.' }
}

function Invoke-Backend([string[]] $Arguments) {
    Require-Venv
    Push-Location -LiteralPath $backendDir
    try { Invoke-Tool $backendPython $Arguments } finally { Pop-Location }
}

function Invoke-BackendTests([string[]] $Arguments) {
    $previousAuthProvider = $env:AUTH_PROVIDER
    $env:AUTH_PROVIDER = 'local'
    try { Invoke-Backend $Arguments } finally { $env:AUTH_PROVIDER = $previousAuthProvider }
}

function Invoke-Npm([string[]] $Arguments) {
    Use-Node24
    Push-Location -LiteralPath $frontendDir
    try { Invoke-Tool 'npm.cmd' $Arguments } finally { Pop-Location }
}

switch ($Action) {
    'Setup' {
        Use-Node24
        if (!(Get-Command uv -ErrorAction SilentlyContinue)) {
            throw 'uv is required for setup. See docs/DEVELOPMENT_SETUP.md.'
        }
        if (!(Test-Path -LiteralPath $backendPython)) {
            Invoke-Tool 'uv' @('python', 'install', '3.12', '--no-bin')
            Invoke-Tool 'uv' @('venv', '--python', '3.12', (Join-Path $backendDir '.venv'))
        }
        Invoke-Tool $backendPython @('-c', 'import sys; assert sys.version_info[:2] == (3, 12)')
        Invoke-Tool 'uv' @(
            'pip', 'sync', '--python', $backendPython,
            (Join-Path $backendDir 'requirements.txt'), (Join-Path $backendDir 'requirements-dev.txt')
        )
        Invoke-Npm @('ci', '--no-audit', '--no-fund')
    }
    'Backend' {
        Require-Venv
        Invoke-Tool $backendPython @((Join-Path $PSScriptRoot 'local_auth.py'))
        Invoke-Backend @('-m', 'app')
    }
    'Frontend' { Invoke-Npm @('run', 'dev') }
    'VideoWorker' { Invoke-Backend @('-m', 'app.analysis.video.worker') }
    { $_ -in 'DatabaseStart', 'DatabaseStop' } {
        Require-Venv
        $verb = @{ DatabaseStart = 'start'; DatabaseStop = 'stop' }[$Action]
        $mongoArgs = @((Join-Path $PSScriptRoot 'local_mongo.py'), $verb)
        if ($MongodPath) { $mongoArgs += @('--mongod', $MongodPath) }
        Invoke-Tool $backendPython $mongoArgs
    }
    'TestBackend' { Invoke-BackendTests @('-m', 'pytest', '-m', 'not mongodb') }
    'TestDatabase' {
        $previousOptIn = $env:TRUSTGATE_RUN_MONGODB_INTEGRATION
        $previousAuthProvider = $env:AUTH_PROVIDER
        $env:TRUSTGATE_RUN_MONGODB_INTEGRATION = '1'
        $env:AUTH_PROVIDER = 'local'
        try { Invoke-Backend @('-m', 'pytest', '-m', 'mongodb') }
        finally {
            $env:TRUSTGATE_RUN_MONGODB_INTEGRATION = $previousOptIn
            $env:AUTH_PROVIDER = $previousAuthProvider
        }
    }
    'TestFrontend' { Invoke-Npm @('test') }
    'Lint' {
        Invoke-Backend @('-m', 'ruff', 'check', 'app', 'tests', '../scripts')
        Invoke-Npm @('run', 'lint')
    }
    'Build' { Invoke-Npm @('run', 'build') }
    'Check' {
        Use-Node24
        Invoke-Tool 'node' @('--version')
        Invoke-Tool 'npm.cmd' @('--version')
        Invoke-Tool 'git' @('--version')
        Require-Venv
        Invoke-Tool $backendPython @('--version')
        foreach ($probe in 'health', 'ready') {
            try {
                $result = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri "http://127.0.0.1:8000/api/v1/$probe"
                Write-Output "$probe HTTP $($result.StatusCode) $($result.Content)"
            } catch {
                if ($_.Exception.Response) {
                    Write-Output "$probe HTTP $([int]$_.Exception.Response.StatusCode)"
                } else {
                    Write-Output "$probe unavailable"
                }
            }
        }
    }
}
