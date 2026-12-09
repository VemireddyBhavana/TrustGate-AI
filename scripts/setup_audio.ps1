param([ValidateSet('small', 'base')][string] $Variant = 'small')

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$audioPython = Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
$audioTarget = Join-Path $projectRoot ".local/audio-model/$Variant"
$env:UV_CACHE_DIR = Join-Path $projectRoot '.local/uv-cache'

if (!(Test-Path -LiteralPath $audioPython)) {
    throw 'Run scripts/dev.ps1 Setup before adding the optional audio runtime.'
}
$ffmpeg = Get-Command ffmpeg -CommandType Application
$ffprobe = Get-Command ffprobe -CommandType Application
& $ffmpeg.Source -version | Select-Object -First 1
& $ffprobe.Source -version | Select-Object -First 1
& uv pip install --python $audioPython -r (Join-Path $projectRoot 'backend/requirements-audio.txt')
if ($LASTEXITCODE -ne 0) { throw 'The optional audio runtime could not be installed.' }

New-Item -Path $audioTarget -ItemType Directory -Force | Out-Null
Push-Location -LiteralPath (Join-Path $projectRoot 'backend')
try {
    $manifest = & $audioPython -c 'import json, sys; from app.analysis.audio.speech import MODELS; print(json.dumps(MODELS[sys.argv[1]]))' $Variant
    if ($LASTEXITCODE -ne 0) { throw 'The pinned speech manifest could not be loaded.' }
    $model = $manifest | ConvertFrom-Json
    foreach ($entry in $model.files.PSObject.Properties) {
        $destination = Join-Path $audioTarget $entry.Name
        if ((Test-Path -LiteralPath $destination) -and
            (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash -eq $entry.Value) {
            continue
        }
        $partial = "$destination.download"
        $source = "https://huggingface.co/Systran/faster-whisper-$Variant/resolve/$($model.revision)/$($entry.Name)"
        try {
            & curl.exe --fail --silent --show-error --location --max-time 150 --output $partial $source
            if ($LASTEXITCODE -ne 0) { throw "Download failed for $($entry.Name)." }
            if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ne $entry.Value) {
                throw "Checksum mismatch for $($entry.Name)."
            }
            Move-Item -LiteralPath $partial -Destination $destination -Force
        } finally {
            if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial }
        }
    }
} finally {
    Pop-Location
}
Write-Output "Pinned local $Variant speech model verified. Set ENABLE_AUDIO_ANALYSIS=true before starting the backend."
