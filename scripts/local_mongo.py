"""Start or stop a disposable Windows localhost replica set for this workspace."""

import argparse
import asyncio
import json
import msvcrt
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager, suppress
from pathlib import Path

from pymongo import AsyncMongoClient
from pymongo.errors import AutoReconnect, OperationFailure, PyMongoError

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / ".local" / "mongo"
RUNTIMES = ROOT / ".local" / "runtime"
CA = LOCAL / "ca.pem"
SERVER_PEM = LOCAL / "server.pem"
STATE = LOCAL / "bootstrap.json"
APP_ENV = LOCAL / "client.env"
VIDEO_WORKER_LOCAL = ROOT / ".local" / "video-worker"
VIDEO_WORKER_ENV = VIDEO_WORKER_LOCAL / "worker.env"
HOST = "localhost"
PORT = int(os.environ.get("TRUSTGATE_MONGO_PORT", "27028"))
REPLICA = "trustgate-dev"
DATABASE = os.environ.get("TRUSTGATE_MONGO_DATABASE", "trustgate_ai_dev")
ADMIN_USER = "trustgate_local_admin"
APP_USER = "trustgate_local_app"
VIDEO_WORKER_USER = "trustgate_video_job_worker"
VIDEO_WORKER_ROLE = "trustgateVideoJobCollectionWorker"

if not 1024 <= PORT <= 65535:
    raise RuntimeError("TRUSTGATE_MONGO_PORT must be an unprivileged TCP port.")
if not re.fullmatch(r"trustgate_ai_[a-zA-Z0-9_]{1,52}", DATABASE):
    raise RuntimeError("TRUSTGATE_MONGO_DATABASE must use the trustgate_ai_ prefix.")

if STATE.is_file():
    _saved_settings = json.loads(STATE.read_text(encoding="utf-8"))
    PORT = int(_saved_settings.get("port", PORT))
    DATABASE = _saved_settings.get("database", DATABASE)
    if not 1024 <= PORT <= 65535:
        raise RuntimeError("The saved workspace MongoDB port is invalid.")
    if not re.fullmatch(r"trustgate_ai_[a-zA-Z0-9_]{1,52}", DATABASE):
        raise RuntimeError("The saved workspace MongoDB database name is invalid.")


def private_directory(directory: Path = LOCAL) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    system_directory = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32"
    user = subprocess.check_output(
        [str(system_directory / "whoami.exe"), "/user", "/fo", "csv", "/nh"], text=True
    )
    sid = user.strip().rsplit(",", 1)[-1].strip('"')
    if not sid.startswith("S-1-"):
        raise RuntimeError(
            "Could not identify the current Windows user to protect local keys."
        )
    subprocess.run(
        [
            str(system_directory / "icacls.exe"),
            str(directory),
            "/inheritance:r",
            "/grant:r",
            f"*{sid}:(OI)(CI)F",
            "*S-1-5-18:(OI)(CI)F",
        ],
        check=True,
        capture_output=True,
    )


def write_private(path: Path, value: str) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


@contextmanager
def workspace_lock():
    with (LOCAL / "launcher.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError(
                "Another workspace MongoDB start or stop is in progress."
            ) from None
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def create_keys(openssl: str) -> None:
    if SERVER_PEM.is_file() and CA.is_file():
        return
    extensions = LOCAL / "server.ext"
    extensions.write_text(
        "basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth,clientAuth\n"
        "subjectAltName=DNS:localhost,IP:127.0.0.1\n",
        encoding="ascii",
    )
    commands = [
        [
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-sha256",
            "-days",
            "365",
            "-subj",
            "/CN=TrustGate Local MongoDB CA",
            "-keyout",
            "ca.key",
            "-out",
            "ca.pem",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
        ],
        [
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            "/CN=localhost",
            "-keyout",
            "server.key",
            "-out",
            "server.csr",
        ],
        [
            "x509",
            "-req",
            "-in",
            "server.csr",
            "-CA",
            "ca.pem",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-sha256",
            "-days",
            "365",
            "-extfile",
            "server.ext",
            "-out",
            "server.crt",
        ],
    ]
    for command in commands:
        subprocess.run([openssl, *command], cwd=LOCAL, check=True, capture_output=True)
    server_certificate = (LOCAL / "server.crt").read_text(encoding="ascii")
    server_key = (LOCAL / "server.key").read_text(encoding="ascii")
    write_private(SERVER_PEM, server_certificate + server_key)


def find_mongod(explicit_path: str | None) -> str:
    if explicit_path:
        resolved = Path(explicit_path).expanduser().resolve(strict=True)
        if resolved.name.lower() != "mongod.exe" or not resolved.is_file():
            raise RuntimeError("The selected executable must be mongod.exe.")
        return str(resolved)
    portable = sorted(RUNTIMES.glob("mongodb-win*/bin/mongod.exe"), reverse=True)
    executable = str(portable[0]) if portable else shutil.which("mongod.exe")
    if not executable:
        raise RuntimeError(
            "MongoDB is unavailable. Supply a project-local or installed mongod.exe."
        )
    return executable


def find_openssl() -> str:
    on_path = shutil.which("openssl.exe")
    if on_path:
        return on_path
    git_ssl = Path(r"C:\Program Files\Git\mingw64\bin\openssl.exe")
    if git_ssl.is_file():
        return str(git_ssl)
    raise RuntimeError(
        "OpenSSL is unavailable. Install Git for Windows or make OpenSSL available."
    )


def read_credentials() -> dict[str, str]:
    return json.loads(STATE.read_text(encoding="utf-8"))


def open_client(
    username: str | None = None, password: str | None = None, db: str = "admin"
):
    return AsyncMongoClient(
        HOST,
        PORT,
        directConnection=True,
        tls=True,
        tlsCAFile=str(CA),
        username=username,
        password=password,
        authSource=db,
        serverSelectionTimeoutMS=1000,
        timeoutMS=2500,
    )


def port_is_busy() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(("127.0.0.1", PORT))
        except OSError:
            return True
    return False


async def wait_for_primary() -> None:
    async with open_client() as client:
        for _ in range(30):
            try:
                hello = await client.admin.command("hello")
                break
            except AutoReconnect:
                await asyncio.sleep(0.25)
        else:
            raise RuntimeError(
                "The workspace MongoDB did not answer with its TLS certificate."
            )
        if hello.get("setName") is None:
            await client.admin.command(
                "replSetInitiate",
                {"_id": REPLICA, "members": [{"_id": 0, "host": f"{HOST}:{PORT}"}]},
            )
        for _ in range(30):
            hello = await client.admin.command("hello")
            if hello.get("setName") == REPLICA and hello.get("isWritablePrimary"):
                return
            await asyncio.sleep(0.5)
    raise RuntimeError("The workspace replica set did not elect a primary.")


async def provision_users(credentials: dict[str, str]) -> None:
    if not credentials.get("worker"):
        credentials["worker"] = secrets.token_urlsafe(32)
        write_private(STATE, json.dumps(credentials))
    async with open_client(ADMIN_USER, credentials["admin"]) as admin:
        try:
            await admin.admin.command("ping")
        except OperationFailure as error:
            if error.code != 18:
                raise
            # MongoDB permits this local bootstrap only until the first user exists.
            async with open_client() as bootstrap:
                await bootstrap.admin.command(
                    "createUser", ADMIN_USER, pwd=credentials["admin"], roles=["root"]
                )
    async with open_client(ADMIN_USER, credentials["admin"]) as admin:
        db = admin[DATABASE]
        await migrate_project_validators(db)
        users = await db.command("usersInfo", APP_USER)
        if not users["users"]:
            await db.command(
                "createUser", APP_USER, pwd=credentials["app"], roles=["readWrite"]
            )
        privileges = [
            {
                "resource": {"db": DATABASE, "collection": "video_worker_jobs"},
                "actions": ["find", "update"],
            },
            {
                "resource": {"db": DATABASE, "collection": "video_queue_state"},
                "actions": ["find", "update"],
            },
        ]
        roles = await db.command("rolesInfo", VIDEO_WORKER_ROLE, showPrivileges=True)
        if roles["roles"]:
            await db.command("updateRole", VIDEO_WORKER_ROLE, privileges=privileges, roles=[])
        else:
            await db.command("createRole", VIDEO_WORKER_ROLE, privileges=privileges, roles=[])
        worker_users = await db.command("usersInfo", VIDEO_WORKER_USER)
        if worker_users["users"]:
            await db.command(
                "updateUser", VIDEO_WORKER_USER, pwd=credentials["worker"],
                roles=[{"role": VIDEO_WORKER_ROLE, "db": DATABASE}],
            )
        else:
            await db.command(
                "createUser", VIDEO_WORKER_USER, pwd=credentials["worker"],
                roles=[{"role": VIDEO_WORKER_ROLE, "db": DATABASE}],
            )
    async with open_client(APP_USER, credentials["app"], DATABASE) as app:
        await app[DATABASE].command("listCollections", nameOnly=True)
    async with open_client(VIDEO_WORKER_USER, credentials["worker"], DATABASE) as worker:
        await worker[DATABASE]["video_worker_jobs"].find_one({}, projection={"_id": 1})
        await worker[DATABASE]["video_queue_state"].find_one(
            {"_id": "global"}, projection={"_id": 1}
        )
        for restricted_collection in ("video_jobs", "incidents"):
            try:
                await worker[DATABASE][restricted_collection].find_one({}, projection={"_id": 1})
            except OperationFailure as error:
                if error.code != 13:
                    raise
            else:
                raise RuntimeError(f"The video worker user can read {restricted_collection}.")
    uri = f"mongodb://{APP_USER}:{credentials['app']}@{HOST}:{PORT}/?authSource={DATABASE}&replicaSet={REPLICA}"
    write_private(
        APP_ENV,
        f'MONGODB_URI="{uri}"\nMONGODB_DATABASE={DATABASE}\nMONGODB_TLS_CA_FILE="{CA.as_posix()}"\n',
    )
    worker_uri = (
        f"mongodb://{VIDEO_WORKER_USER}:{credentials['worker']}@{HOST}:{PORT}/"
        f"?authSource={DATABASE}&replicaSet={REPLICA}"
    )
    private_directory(VIDEO_WORKER_LOCAL)
    write_private(
        VIDEO_WORKER_ENV,
        f'TRUSTGATE_VIDEO_WORKER_MONGODB_URI="{worker_uri}"\n'
        f"TRUSTGATE_VIDEO_WORKER_MONGODB_DATABASE={DATABASE}\n"
        f'TRUSTGATE_VIDEO_WORKER_MONGODB_TLS_CA_FILE="{CA.as_posix()}"\n',
    )


async def migrate_project_validators(database) -> None:
    # Only upgrade recognized validators in the dedicated workspace database.
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        from app.db.auth import (
            LEGACY_AUDIT_VALIDATOR,
            LEGACY_AUTH_TOKEN_VALIDATOR,
            LEGACY_USER_VALIDATOR,
            PHASE4_AUDIT_VALIDATOR,
            PHASE8_AUDIT_VALIDATOR,
            PRE_RECOVERY_AUTH_TOKEN_VALIDATOR,
            VALIDATORS,
        )
        from app.db.messages import (
            MESSAGE_VALIDATORS,
            PHASE4_INCIDENT_VALIDATOR,
            PHASE5_INCIDENT_VALIDATOR,
            PHASE9_INCIDENT_VALIDATOR,
        )
    finally:
        sys.path.pop(0)
    migrations = (
        (
            "audit_logs",
            (LEGACY_AUDIT_VALIDATOR, PHASE4_AUDIT_VALIDATOR, PHASE8_AUDIT_VALIDATOR),
            VALIDATORS["audit_logs"],
        ),
        ("users", (LEGACY_USER_VALIDATOR,), VALIDATORS["users"]),
        (
            "auth_tokens",
            (PRE_RECOVERY_AUTH_TOKEN_VALIDATOR, LEGACY_AUTH_TOKEN_VALIDATOR),
            VALIDATORS["auth_tokens"],
        ),
        (
            "incidents",
            (
                PHASE4_INCIDENT_VALIDATOR,
                PHASE5_INCIDENT_VALIDATOR,
                PHASE9_INCIDENT_VALIDATOR,
            ),
            MESSAGE_VALIDATORS["incidents"],
        ),
    )
    for name, prior, current in migrations:
        info = await database.command("listCollections", filter={"name": name})
        rows = info["cursor"]["firstBatch"]
        if rows and rows[0].get("options", {}).get("validator") in prior:
            await database.command("collMod", name, validator=current)


async def start(mongod: str | None) -> None:
    if port_is_busy():
        if not STATE.is_file() or not CA.is_file():
            raise RuntimeError(
                f"MongoDB port {PORT} is in use by an unrecognized process."
            )
        credentials = read_credentials()
        async with open_client(ADMIN_USER, credentials["admin"]) as admin:
            hello = await admin.admin.command("hello")
        if hello.get("setName") != REPLICA:
            raise RuntimeError(f"Port {PORT} is in use by another replica set.")
        await provision_users(credentials)
        print("Workspace MongoDB is already running.")
        return

    mongod_path = find_mongod(mongod)
    credentials = (
        read_credentials()
        if STATE.is_file()
        else {
            "admin": secrets.token_urlsafe(32),
            "app": secrets.token_urlsafe(32),
            "worker": secrets.token_urlsafe(32),
        }
    )
    credentials["port"] = PORT
    credentials["database"] = DATABASE
    write_private(STATE, json.dumps(credentials))
    keyfile = LOCAL / "replica.key"
    if not keyfile.is_file():
        write_private(
            keyfile, secrets.token_urlsafe(64).replace("_", "/").replace("-", "+")
        )
    if not SERVER_PEM.is_file() or not CA.is_file():
        create_keys(find_openssl())
    data = LOCAL / "data"
    data.mkdir(exist_ok=True)
    process = await asyncio.to_thread(
        subprocess.Popen,
        [
            mongod_path,
            "--dbpath",
            str(data),
            "--bind_ip",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--replSet",
            REPLICA,
            "--keyFile",
            str(keyfile),
            "--tlsMode",
            "requireTLS",
            "--tlsCertificateKeyFile",
            str(SERVER_PEM),
            "--tlsCAFile",
            str(CA),
            "--tlsAllowConnectionsWithoutCertificates",
            "--wiredTigerCacheSizeGB",
            "0.25",
            "--logpath",
            str(LOCAL / "mongod.log"),
            "--logappend",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        await wait_for_primary()
        await provision_users(credentials)
    except BaseException:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        raise
    print(
        f"Workspace MongoDB is running at localhost:{PORT} with TLS and authentication."
    )


async def stop() -> None:
    if not port_is_busy():
        print("Workspace MongoDB is already stopped.")
        return
    if not STATE.is_file() or not CA.is_file():
        raise RuntimeError("Cannot identify a workspace MongoDB instance to stop.")
    async with open_client(ADMIN_USER, read_credentials()["admin"]) as admin:
        hello = await admin.admin.command("hello")
        if hello.get("setName") != REPLICA:
            raise RuntimeError(
                "Cannot stop a replica set belonging to another application."
            )
        with suppress(AutoReconnect):
            await admin.admin.command("shutdown", force=True, timeoutSecs=3)
    for _ in range(40):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.25):
                pass
        except OSError:
            print("Workspace MongoDB stopped. Development data was retained.")
            return
        await asyncio.sleep(0.25)
    raise RuntimeError("MongoDB has not confirmed shutdown. Check the local log.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop"])
    parser.add_argument("--mongod")
    args = parser.parse_args()
    try:
        if args.action == "start":
            private_directory()
        if LOCAL.is_dir():
            with workspace_lock():
                asyncio.run(start(args.mongod) if args.action == "start" else stop())
        else:
            asyncio.run(stop())
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except (OSError, PyMongoError, subprocess.SubprocessError) as error:
        raise SystemExit(
            f"Local MongoDB setup failed ({type(error).__name__}). Check .local/mongo/mongod.log."
        ) from None


if __name__ == "__main__":
    main()
