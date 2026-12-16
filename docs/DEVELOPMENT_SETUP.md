# Development setup on Windows

Run these commands from the repository root (shown here as `D:\TrustGate-AI`). The home page displays two independent checks. **Backend API** means the FastAPI process answered. **Database** means the API reached MongoDB, recognized a transaction-capable topology, and checked access to the dedicated database.

## Required tools

| Tool | Project baseline |
| --- | --- |
| PowerShell and Git for Windows | Git `2.49.0.windows.1` was verified. The Git distribution's OpenSSL can generate a private local CA. |
| Node.js and npm | Node.js 24 LTS, verified `24.23.0` with npm `11.21.3`. `npm.cmd` works with Windows PowerShell. |
| Python and uv | Python 3.12, verified `3.12.13` with uv `0.11.3`. The setup script creates the virtual environment. |
| MongoDB Community Server | Verified Windows x64 8.0.40 portable ZIP. Use the project launcher to create an authenticated one-node replica set. A Windows service, Docker, Atlas, `mongosh`, and a database GUI are unnecessary for this workflow. |
| FFmpeg and FFprobe | Optional project-local tools, pinned to the Gyan 9.1 essentials build for real media-processing checks. The application media features remain disabled by default. |
| Browser and editor | Use an installed browser for the status page. VS Code `1.149.1` was detected and is optional. |

FFmpeg and FFprobe are needed only to run real local media-processing checks; audio/video processing and unvalidated media detection models remain disabled by default. A GPU and model checkpoints are not needed for this setup. Reserve a few GiB for portable runtimes, packages, and MongoDB artifacts. Download Git or uv from their official distribution pages if either is missing. uv's own Windows ZIP can be unpacked into a project-local directory and added to `PATH` for the current terminal. [Git for Windows](https://gitforwindows.org/) · [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

## Install once

If Node 24 and `mongod.exe` are already installed, the launcher can use them. Otherwise place their extracted Windows x64 directories in `.local/runtime`. Use the publisher's checksum before extracting a download. [Node.js 24.23.0 downloads](https://nodejs.org/dist/v24.23.0/) · [MongoDB Community ZIP installation](https://www.mongodb.com/docs/v8.0/tutorial/install-mongodb-on-windows-zip/)

PowerShell download and verification commands for the versions used in this workspace:

```powershell
Set-Location -LiteralPath 'D:\TrustGate-AI'
$runtime = New-Item -ItemType Directory -Force -Path '.local\runtime'
$downloadDirectory = New-Item -ItemType Directory -Force -Path '.local\runtime\downloads'
$nodeZip = 'node-v24.23.0-win-x64.zip'
$mongoZip = 'mongodb-windows-x86_64-8.0.40.zip'
$nodeBase = 'https://nodejs.org/dist/v24.23.0'
$mongoBase = 'https://fastdl.mongodb.org/windows'
$nodeSums = (Invoke-WebRequest -UseBasicParsing "$nodeBase/SHASUMS256.txt").Content
$nodeLine = ($nodeSums -split '\r?\n') | Select-String -SimpleMatch $nodeZip | Select-Object -First 1
$mongoResponse = Invoke-WebRequest -UseBasicParsing "$mongoBase/$mongoZip.sha256"
$mongoSum = if ($mongoResponse.Content -is [byte[]]) {
    [Text.Encoding]::ASCII.GetString([byte[]]$mongoResponse.Content)
} else { [string]$mongoResponse.Content }
$runtimePackages = @(
    @{ Zip = $nodeZip; Base = $nodeBase; Sha = [regex]::Match($nodeLine.Line, '^\w{64}').Value; Directory = 'node-v24.23.0-win-x64' },
    @{ Zip = $mongoZip; Base = $mongoBase; Sha = [regex]::Match($mongoSum, '\b[0-9a-fA-F]{64}\b').Value; Directory = $null }
)
foreach ($download in $runtimePackages) {
    if (!$download.Sha) { throw 'Publisher checksum is missing.' }
    $archive = Join-Path $downloadDirectory.FullName $download.Zip
    if (!(Test-Path -LiteralPath $archive)) {
        Invoke-WebRequest -UseBasicParsing "$($download.Base)/$($download.Zip)" -OutFile $archive
    }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ine $download.Sha) {
        throw "Checksum mismatch for $($download.Zip)"
    }
    if ($download.Directory) {
        $nodeBinary = Join-Path $runtime.FullName "$($download.Directory)\node.exe"
        $nodeDirectory = Join-Path $runtime.FullName $download.Directory
        if ((Test-Path -LiteralPath $nodeDirectory) -and !(Test-Path -LiteralPath $nodeBinary)) {
            throw 'An incomplete Node.js directory exists; inspect it before replacing files.'
        }
        $installed = Test-Path -LiteralPath $nodeBinary
    } else {
        $mongoBinary = Get-ChildItem -LiteralPath $runtime.FullName -Directory |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'bin\mongod.exe') } |
            Select-Object -First 1
        $mongoFolder = Get-ChildItem -LiteralPath $runtime.FullName -Directory |
            Where-Object Name -Like 'mongodb-win*' | Select-Object -First 1
        if ($mongoFolder -and !$mongoBinary) {
            throw 'An incomplete MongoDB directory exists; inspect it before replacing files.'
        }
        $installed = [bool]$mongoBinary
    }
    if (!$installed) { Expand-Archive -LiteralPath $archive -DestinationPath $runtime.FullName }
}
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Setup
```

For audio/video processing tests, download the pinned Windows essentials archive and verify Gyan's published SHA-256 before extracting it into the ignored project-local media directory. [FFmpeg's Windows download page](https://ffmpeg.org/download.html) links to [Gyan's 9.1 release](https://github.com/GyanD/codexffmpeg/releases/tag/9.1).

```powershell
$ffmpegZip = 'ffmpeg-9.1-essentials_build.zip'
$ffmpegUrl = 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'
$ffmpegSha = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
$downloads = New-Item -ItemType Directory -Force -Path '.local\runtime\downloads'
$ffmpegArchive = Join-Path $downloads.FullName $ffmpegZip
if (!(Test-Path -LiteralPath $ffmpegArchive)) {
    Invoke-WebRequest -UseBasicParsing $ffmpegUrl -OutFile $ffmpegArchive
}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $ffmpegArchive).Hash -ine $ffmpegSha) {
    throw 'FFmpeg archive checksum mismatch.'
}
$extract = Join-Path $downloads.FullName 'ffmpeg-9.1-extract'
$ffmpegTarget = Join-Path (New-Item -ItemType Directory -Force -Path '.local\ffmpeg').FullName 'ffmpeg-9.1'
if ((Test-Path -LiteralPath $extract) -or (Test-Path -LiteralPath $ffmpegTarget)) {
    throw 'FFmpeg extraction target already exists; inspect it before continuing.'
}
Expand-Archive -LiteralPath $ffmpegArchive -DestinationPath $extract
$ffmpegSource = Get-ChildItem -LiteralPath $extract -Directory | Select-Object -First 1
if (!$ffmpegSource) { throw 'FFmpeg archive has no top-level directory.' }
Move-Item -LiteralPath $ffmpegSource.FullName -Destination $ffmpegTarget
```

`Setup` installs the Python dependencies from `requirements.txt` and `requirements-dev.txt` and the frontend dependencies from `package-lock.json`. The `RemoteSigned` argument applies to the child PowerShell process only. Settings on the machine and user profiles stay in their existing scopes.

## Start the database and services

In a PowerShell terminal at the project root:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 DatabaseStart
```

If you use an existing installed binary, add `-MongodPath 'C:\path\to\mongod.exe'`. The launcher binds MongoDB to IPv4 loopback on port `27028`, initializes `trustgate-dev`, and creates dedicated local administrator and application users. It generates separate random credentials and a replica key, sets up TLS with a workspace-specific CA, and stores development data under `.local/mongo/data`. The API receives only the `readWrite` account for `trustgate_ai_dev`. The launcher uses the MongoDB localhost exception only for first-user bootstrap and verifies access after login. [MongoDB replica-set authentication](https://www.mongodb.com/docs/manual/tutorial/deploy-replica-set-with-keyfile-access-control/)

Open two PowerShell terminals at the same project root. Run one command in each:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Backend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Frontend
```

| Local URL | Purpose |
| --- | --- |
| `http://localhost:5173` | React prototype and service status checked on request |
| `http://localhost:5173/register`, `/login`, `/forgot-password`, `/resend-verification`, `/verify-email`, `/reset-password` | Firebase registration, sign-in, hosted email verification, and password recovery |
| `http://localhost:5173/dashboard`, `/scan`, `/audio`, `/financial`, `/beneficiaries`, `/incidents`, `/simulations` | Authenticated local product workspace; payments are simulated |
| `http://localhost:5173/profile`, `/security`, `/ai-assistant`, `/status` | Profile/security preferences, consent-gated assistant, and service status |
| `http://localhost:5173/scan`, `/incidents` | Owner-only message scanning and incident history |
| `http://127.0.0.1:8000/api/v1/health` | FastAPI process health, independent of MongoDB |
| `http://127.0.0.1:8000/api/v1/ready` | Transaction-capable MongoDB readiness, `503` if unavailable |
| `http://127.0.0.1:8000/openapi.json` | The local OpenAPI schema |

## Configuration files

- No config copy is required for the default launcher. For manual overrides, copy `backend/.env.example` to `backend/.env` or `frontend/.env.example` to `frontend/.env` only if the destination is absent. The root template documents the two component scopes.
- The backend reads its generated `.local/mongo/client.env`, then `backend/.env`, then process environment overrides. The MongoDB URI and TLS CA file are supplied by the launcher. To use a separately authorized development server, supply its credentialed TLS URI and database name. Only use a local scratch database for the provided transaction suite. Use the exact browser Origin `http://localhost:5173` for both `AUTH_BROWSER_ORIGINS` and `CORS_ALLOWED_ORIGINS`.
- The frontend uses the same-origin `VITE_API_BASE` path `/api/v1`, and Vite forwards `/api` to the configured `DEV_BACKEND_ORIGIN`. If you change `API_PORT`, update the proxy target to match. Treat every `VITE_` variable as public.
- The `Backend` action provisions two independent authentication keys in the ignored, restricted `.local/auth-current/runtime.env` if the file is absent. The development script selects this stable directory by default; an explicitly set `$env:TRUSTGATE_AUTH_DIR` remains in effect. Keep the selected directory private and stable across restarts. Losing the keys invalidates existing browser credentials. Direct backend startup without configured keys can serve health checks while account endpoints return `503`. Simulated payments are enforced by settings validation. Media and Gemini default to disabled. Copy `backend/.env.example` to the ignored `backend/.env`, then configure the Firebase project ID, Web API key, and Web App ID before starting Firebase-backed authentication. The TestBackend and TestDatabase actions temporarily select the local provider so test fixtures do not read or contact the private Firebase project; dedicated adapter tests use synthetic Firebase responses. Firebase account emails are separate from unavailable TrustGate-specific notices. For provider boundaries, see [EMAIL_DELIVERY_GUIDE.md](EMAIL_DELIVERY_GUIDE.md); for browser and session behavior, see the [authentication guide](AUTHENTICATION_GUIDE.md).
- `DatabaseStart` upgrades only recognized earlier project validators in the dedicated development database (including account, audit and incident schemas) and refuses unknown validator shapes. Restart the API after changing the local database or provider configuration. `SCAM_MODEL_PATH` can point to another trusted local JSON artifact with its SHA-256 sidecar. By default the API looks in `.local/scam-model/`.

## Train and evaluate the SMS model

Install the project dependencies with `dev.ps1 Setup`. From the workspace root, download only the UCI archive and extract its known data member. The commands verify the archive before writing the data.

```powershell
$raw = New-Item -Force -ItemType Directory datasets\raw
$archive = Join-Path $raw.FullName 'uci-sms-spam.zip'
Invoke-WebRequest -UseBasicParsing 'https://archive.ics.uci.edu/static/public/228/sms+spam+collection.zip' -OutFile $archive
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ine '1587ea43e58e82b14ff1f5425c88e17f8496bfcdb67a583dbff9eefaf9963ce3') { throw 'UCI archive checksum mismatch' }
& .\backend\.venv\Scripts\python.exe -c "from pathlib import Path; from zipfile import ZipFile; p=Path('datasets/raw'); (p/'SMSSpamCollection').write_bytes(ZipFile(p/'uci-sms-spam.zip').read('SMSSpamCollection'))"
Push-Location backend
try {
    & .\.venv\Scripts\python.exe -m app.analysis.training --dataset ..\datasets\raw\SMSSpamCollection --artifact ..\.local\scam-model\model.json --report ..\.local\scam-model\training-report.json
    & .\.venv\Scripts\python.exe -m app.analysis.training --dataset ..\datasets\raw\SMSSpamCollection --artifact ..\.local\scam-model\model.json --report ..\.local\scam-model\evaluation-repeat.json --evaluate-only
} finally { Pop-Location }
```

The saved Phase 4 [evaluation report](scam-evaluation.json) includes the benchmark scores, split counts, artifact size and latency. Local timings can vary. `TestDatabase` requires the trained artifact for its real-inference cases.

## Folder layout

`frontend/src/pages`, `hooks`, and `services` hold the status UI and real API calls. `backend/app/api/routes` defines the health probes. `backend/app/core` holds configuration and logging, and `backend/app/db` owns MongoDB connectivity. Backend and frontend tests sit with their code. `scripts` holds the Windows startup workflow and the portable database launcher. Data, runtimes, and generated secrets stay local in ignored directories. AI, worker, delivery, deployment, and business-model directories can be added when their first components are implemented.

## Check and test

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Check
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 TestBackend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 TestDatabase
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 TestFrontend
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Lint
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Build
```

`TestDatabase` explicitly opts into the dedicated replica set. The runner creates uniquely named collections for transaction and authentication tests and drops only those collections. `TestFrontend` uses controlled API responses. For live verification, open `/profile` before sign-in, register a synthetic demo account, sign in, reload the profile, sign out, and confirm that `/profile` returns to sign-in. Use **Check again** on the status page after restarting a service.

## Troubleshoot and stop safely

| Symptom | Action |
| --- | --- |
| UI says the API is unavailable | Start `Backend`. Check port `8000` and the Vite proxy target. |
| Vite reports another process at `5173` | Reuse the existing `http://localhost:5173` server. To restart it, stop that Vite terminal with `Ctrl+C` first, then start one frontend process. Do not bypass Vite's project lock. |
| API is online and database unavailable | Run `DatabaseStart`. The API remains reachable even when the database is down. Check the scoped MongoDB log for a replica-set or TLS setup issue without sharing credentials. |
| Port `27028` is already in use | The launcher checks its own TLS trust and credentials. Identify the other service before choosing a separate project setup. |
| TLS certificate has expired | Replace the workspace certificates through an explicit local maintenance operation. Keep hostname and CA validation enabled. |
| PowerShell reports `npm.ps1` is blocked | Use `npm.cmd` or the development script. |
| Node 26 is first on `PATH` | Put the extracted Node 24 directory under `.local/runtime` so the development script selects it. |

Use `Ctrl+C` in the Vite and FastAPI terminals. Then run:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 DatabaseStop
```

The launcher shuts down only its authenticated replica set and preserves the workspace development data.
