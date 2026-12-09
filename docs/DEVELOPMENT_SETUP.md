# Development setup on Windows

This guide starts the Phase 2 prototype from `D:\TrustGate AI`. The browser displays two independent checks. **Backend API** means the FastAPI process answered. **Database** means the API reached MongoDB, recognized a transaction-capable topology, and checked access to the dedicated database.

## Required tools

| Tool | Project baseline |
| --- | --- |
| PowerShell and Git for Windows | Git `2.49.0.windows.1` was verified. The Git distribution's OpenSSL can generate a private local CA. |
| Node.js and npm | Node.js 24 LTS, verified `24.23.0` with npm `11.21.3`. `npm.cmd` works with Windows PowerShell. |
| Python and uv | Python 3.12, verified `3.12.13` with uv `0.11.3`. The setup script creates the virtual environment. |
| MongoDB Community Server | Verified Windows x64 8.0.40 portable ZIP. Use the project launcher to create an authenticated one-node replica set. A Windows service, Docker, Atlas, `mongosh`, and a database GUI are unnecessary for this workflow. |
| Browser and editor | Use an installed browser for the status page. VS Code `1.149.1` was detected and is optional. |

FFmpeg, a discrete GPU, machine-learning packages and model checkpoints belong to optional later phases. Reserve a few GiB for portable runtimes, packages, and MongoDB artifacts. Download Git or uv from their official distribution pages if either is missing. uv's own Windows ZIP can be unpacked into a project-local directory and added to `PATH` for the current terminal. [Git for Windows](https://gitforwindows.org/) · [uv installation](https://docs.astral.sh/uv/getting-started/installation/)

## Install once

If Node 24 and `mongod.exe` are already installed, the launcher can use them. Otherwise place their extracted Windows x64 directories in `.local/runtime`. Use the publisher's checksum before extracting a download. [Node.js 24.23.0 downloads](https://nodejs.org/dist/v24.23.0/) · [MongoDB Community ZIP installation](https://www.mongodb.com/docs/v8.0/tutorial/install-mongodb-on-windows-zip/)

PowerShell download and verification commands for the versions used in this workspace:

```powershell
Set-Location -LiteralPath 'D:\TrustGate AI'
$runtime = New-Item -ItemType Directory -Force -Path '.local\runtime'
$nodeZip = 'node-v24.23.0-win-x64.zip'
$mongoZip = 'mongodb-windows-x86_64-8.0.40.zip'
$nodeBase = 'https://nodejs.org/dist/v24.23.0'
$mongoBase = 'https://fastdl.mongodb.org/windows'
$nodeSums = (Invoke-WebRequest -UseBasicParsing "$nodeBase/SHASUMS256.txt").Content
$nodeLine = ($nodeSums -split '\r?\n') | Select-String -SimpleMatch $nodeZip | Select-Object -First 1
$mongoSum = (Invoke-WebRequest -UseBasicParsing "$mongoBase/$mongoZip.sha256").Content
$downloads = @(
    @{ Zip = $nodeZip; Base = $nodeBase; Sha = [regex]::Match($nodeLine.Line, '^\w{64}').Value },
    @{ Zip = $mongoZip; Base = $mongoBase; Sha = [regex]::Match($mongoSum, '\b[0-9a-fA-F]{64}\b').Value }
)
foreach ($download in $downloads) {
    if (!$download.Sha) { throw 'Publisher checksum is missing.' }
    $archive = Join-Path $runtime.FullName $download.Zip
    Invoke-WebRequest -UseBasicParsing "$($download.Base)/$($download.Zip)" -OutFile $archive
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ine $download.Sha) {
        throw "Checksum mismatch for $($download.Zip)"
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $runtime.FullName
}
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\dev.ps1 Setup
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
| `http://127.0.0.1:5173` | React prototype and real-time-on-request service status |
| `http://127.0.0.1:8000/api/v1/health` | FastAPI process health, independent of MongoDB |
| `http://127.0.0.1:8000/api/v1/ready` | Transaction-capable MongoDB readiness, `503` if unavailable |
| `http://127.0.0.1:8000/openapi.json` | The local OpenAPI schema |

## Configuration files

- No config copy is required for the default launcher. For manual overrides, copy `backend/.env.example` to `backend/.env` or `frontend/.env.example` to `frontend/.env` only if the destination is absent. The root template documents the two component scopes.
- The backend reads its generated `.local/mongo/client.env`, then `backend/.env`, then process environment overrides. The MongoDB URI and TLS CA file are supplied by the launcher. To use a separately authorized development server, supply its credentialed TLS URI and database name. Only use a local scratch database for the provided transaction suite. The default CORS value is an empty JSON array. An example of an exact allowed origin is `["http://127.0.0.1:5173"]`.
- The frontend uses the same-origin `VITE_API_BASE` path `/api/v1`, and Vite forwards `/api` to the configured `DEV_BACKEND_ORIGIN`. If you change `API_PORT`, update the proxy target to match. Treat every `VITE_` variable as public.
- Simulated payments are enforced by settings validation. Media, synthetic-media experiments and live email default to disabled. Authentication endpoints, AI code, and transaction business logic begin in their assigned later phases.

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

`TestDatabase` explicitly opts into the dedicated replica set. The test runner verifies live readiness and creates uniquely named collections for commit and rollback checks. It drops only the temporary collections it creates. `TestFrontend` uses controlled API responses to check the browser component. For a live browser check, start all services, open the prototype, and use **Check again** after each startup or shutdown.

## Troubleshoot and stop safely

| Symptom | Action |
| --- | --- |
| UI says the API is unavailable | Start `Backend`. Check port `8000` and the Vite proxy target. |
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
