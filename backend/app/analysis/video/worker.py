from __future__ import annotations

import asyncio
import os
import re
import shutil
import time
from contextlib import contextmanager
from datetime import timedelta
from functools import partial
from pathlib import Path
from uuid import uuid4

from anyio import to_thread
from bson import ObjectId
from pymongo import AsyncMongoClient, ReturnDocument
from pymongo.errors import OperationFailure, PyMongoError

from app.analysis.scanner import Scanner
from app.analysis.video.media import MediaToolError
from app.analysis.video.pipeline import run_video_pipeline
from app.analysis.video.validation import VideoRejected, inspect_video_file
from app.analysis.video.worker_config import VideoWorkerSettings
from app.core.logging import logger
from app.security.tokens import now_utc
from app.services.audio_analysis import AudioAnalyzer

SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".webm", ".avi", ".mkv"}
HEARTBEAT_STALE_SECONDS = 15
ORPHAN_INPUT_AGE_SECONDS = 60
TEMP_DIRECTORY_AGE_SECONDS = 3600
JOB_FILENAME = re.compile(r"^[a-f0-9]{24}\.(?:mp4|mov|webm|avi|mkv)$")


@contextmanager
def exclusive_worker_lock(directory: Path):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise RuntimeError("Video worker storage is unavailable.")
    lock_path = directory / "worker.lock"
    if lock_path.is_symlink():
        raise RuntimeError("Video worker storage is unavailable.")
    with lock_path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError("Another video worker is already active.") from error
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError("Another video worker is already active.") from error
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def input_path(settings: VideoWorkerSettings, job: dict) -> Path:
    extension = job.get("extension")
    identifier = job.get("_id")
    if extension not in SUPPORTED_EXTENSIONS or not isinstance(identifier, ObjectId):
        raise OSError("Invalid persisted video job input.")
    jobs_directory = settings.video_temp_dir / "jobs"
    if settings.video_temp_dir.is_symlink() or jobs_directory.is_symlink():
        raise OSError("Video job storage is unavailable.")
    root = jobs_directory.resolve()
    path = root / f"{identifier}{extension}"
    resolved = path.resolve(strict=True)
    if path.is_symlink() or not resolved.is_relative_to(root) or not resolved.is_file():
        raise OSError("Video job input is unavailable.")
    return resolved


def worker_is_available(directory: Path, now: float | None = None) -> bool:
    heartbeat = directory / "worker.heartbeat"
    try:
        if heartbeat.is_symlink():
            return False
        age = (time.time() if now is None else now) - heartbeat.stat().st_mtime
        return 0 <= age <= HEARTBEAT_STALE_SECONDS
    except OSError:
        return False


class VideoJobWorker:
    """Consumes only video job records; its MongoDB user has no application-data access."""

    def __init__(
        self,
        jobs,
        settings: VideoWorkerSettings,
        analyzer: AudioAnalyzer | None = None,
        queue_state=None,
    ):
        self.jobs = jobs
        self.settings = settings
        prefix = jobs.name.removesuffix("video_worker_jobs")
        self.queue_state = queue_state or jobs.database[f"{prefix}video_queue_state"]
        self.analyzer = analyzer
        self.worker_id = uuid4().hex
        self.last_cleanup = 0.0

    async def _transaction(self, operation):
        async with self.jobs.database.client.start_session() as session:
            return await session.with_transaction(operation)

    async def _decrement_queued(self, session) -> None:
        updated = await self.queue_state.update_one(
            {"_id": "global", "queued_count": {"$gt": 0}},
            {"$inc": {"queued_count": -1}},
            session=session,
        )
        if updated.modified_count != 1:
            raise RuntimeError("Video queue capacity state is inconsistent.")

    async def claim(self) -> dict | None:
        instant = now_utc()
        lease_grace = getattr(self.settings, "video_lease_grace_seconds", 60)

        async def claim_job(session):
            job = await self.jobs.find_one_and_update(
                {
                    "status": "queued",
                    "queue_expires_at": {"$gt": instant},
                    "purge_at": {"$gt": instant},
                },
                {
                    "$set": {
                        "status": "running",
                        "worker_id": self.worker_id,
                        "started_at": instant,
                        "deadline_at": instant
                        + timedelta(seconds=self.settings.video_job_timeout_seconds),
                        "lease_until": instant
                        + timedelta(
                            seconds=(self.settings.video_job_timeout_seconds + lease_grace)
                        ),
                        "updated_at": instant,
                    },
                    "$inc": {"attempts": 1},
                },
                sort=[("created_at", 1), ("_id", 1)],
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            if job is None:
                return None
            await self._decrement_queued(session)
            timeout_seconds = min(job["timeout_seconds"], self.settings.video_job_timeout_seconds)
            deadline = instant + timedelta(seconds=timeout_seconds)
            lease_until = deadline + timedelta(seconds=lease_grace)
            updated = await self.jobs.update_one(
                {"_id": job["_id"], "status": "running", "worker_id": self.worker_id},
                {"$set": {"deadline_at": deadline, "lease_until": lease_until}},
                session=session,
            )
            if updated.matched_count != 1:
                raise RuntimeError("Claimed video job changed before its deadline was set.")
            job["deadline_at"] = deadline
            job["lease_until"] = lease_until
            return job

        return await self._transaction(claim_job)

    async def expire_jobs(self) -> int:
        instant = now_utc()
        expired = await self.jobs.find(
            {
                "purge_at": {"$gt": instant},
                "$or": [
                    {"status": "queued", "queue_expires_at": {"$lte": instant}},
                    {"status": "running", "lease_until": {"$lte": instant}},
                ],
            },
            projection={"_id": 1, "extension": 1, "worker_id": 1, "status": 1},
        ).to_list(length=20)
        count = 0
        for job in expired:

            async def expire(session):
                update = await self.jobs.update_one(
                    {
                        "_id": job["_id"],
                        "status": job["status"],
                        **({"worker_id": job["worker_id"]} if job.get("worker_id") else {}),
                    },
                    {
                        "$set": {
                            "status": "failed",
                            "error_code": "job_expired",
                            "updated_at": instant,
                        },
                        "$unset": {"worker_id": "", "lease_until": "", "result": ""},
                    },
                    session=session,
                )
                if update.modified_count:
                    if job["status"] == "queued":
                        await self._decrement_queued(session)
                    return True
                return False

            if await self._transaction(expire):
                count += 1
                self._remove_input(job)
        return count

    async def process_one(self) -> bool:
        await self.expire_jobs()
        if time.monotonic() - self.last_cleanup >= 60:
            await self.cleanup_orphans()
            self.last_cleanup = time.monotonic()
        job = await self.claim()
        if job is None:
            return False
        source = None
        try:
            source = input_path(self.settings, job)
            if source.stat().st_size != job["size_bytes"]:
                raise VideoRejected("unreadable_video", "The uploaded video changed in storage.")
            remaining = (job["deadline_at"] - now_utc()).total_seconds()
            if remaining <= 0:
                raise MediaToolError("media_timeout", "Video processing exceeded the time limit.")
            deadline = time.monotonic() + remaining
            validated = await to_thread.run_sync(
                partial(
                    inspect_video_file,
                    source,
                    self.settings,
                    filename=f"upload{job['extension']}",
                    content_type=job["content_type"],
                    deadline=deadline,
                )
            )
            result = await to_thread.run_sync(
                partial(
                    run_video_pipeline,
                    source,
                    validated.probe,
                    job["size_bytes"],
                    self.settings,
                    self.analyzer,
                    deadline=deadline,
                )
            )
            instant = now_utc()
            saved = await self.jobs.update_one(
                {"_id": job["_id"], "status": "running", "worker_id": self.worker_id},
                {
                    "$set": {"status": "ready", "result": result, "updated_at": instant},
                    "$unset": {"worker_id": "", "lease_until": ""},
                },
            )
            if saved.modified_count:
                self._remove_input(job)
            return True
        except VideoRejected as issue:
            await self._fail(job, issue.code)
        except MediaToolError as issue:
            await self._fail(job, issue.code)
        except OSError:
            await self._fail(job, "worker_storage_unavailable")
        except (PyMongoError, OperationFailure):
            logger.error("video_job_database_failure")
            raise
        except Exception:
            logger.error("video_job_failed")
            await self._fail(job, "processing_failed")
        return True

    async def cleanup_orphans(self) -> None:
        root = self.settings.video_temp_dir
        jobs_dir = root / "jobs"
        instant = time.time()
        if jobs_dir.is_dir() and not jobs_dir.is_symlink():
            for path in jobs_dir.iterdir():
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or JOB_FILENAME.fullmatch(path.name) is None
                ):
                    continue
                try:
                    if instant - path.stat().st_mtime < ORPHAN_INPUT_AGE_SECONDS:
                        continue
                    job_id = ObjectId(path.name[:24])
                    job = await self.jobs.find_one({"_id": job_id}, projection={"status": 1})
                    if job is None or job.get("status") in {"ready", "failed", "completed"}:
                        path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("video_job_input_cleanup_failed")
        if not root.is_dir() or root.is_symlink():
            return
        for path in root.iterdir():
            if (
                path.is_symlink()
                or not path.is_dir()
                or not path.name.startswith("trustgate-video-")
            ):
                continue
            try:
                if instant - path.stat().st_mtime >= TEMP_DIRECTORY_AGE_SECONDS:
                    shutil.rmtree(path)
            except OSError:
                logger.warning("video_upload_cleanup_failed")

    async def _fail(self, job: dict, error_code: str) -> None:
        allowed = {
            "unsupported_video",
            "empty_video",
            "unreadable_video",
            "video_too_large",
            "video_too_long",
            "video_resolution_exceeded",
            "media_tools_unavailable",
            "media_timeout",
            "worker_storage_unavailable",
            "processing_failed",
        }
        safe_code = error_code if error_code in allowed else "processing_failed"
        updated = await self.jobs.update_one(
            {"_id": job["_id"], "status": "running", "worker_id": self.worker_id},
            {
                "$set": {"status": "failed", "error_code": safe_code, "updated_at": now_utc()},
                "$unset": {"worker_id": "", "lease_until": "", "result": ""},
            },
        )
        if updated.modified_count:
            self._remove_input(job)

    def _remove_input(self, job: dict) -> None:
        try:
            input_path(self.settings, job).unlink(missing_ok=True)
        except OSError:
            logger.warning("video_job_input_cleanup_failed")

    async def heartbeat(self) -> None:
        await self.jobs.database.command("ping")
        directory = self.settings.video_temp_dir
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = directory / "worker.heartbeat"
        temporary = directory / f".heartbeat-{self.worker_id}.tmp"
        temporary.write_text(self.worker_id, encoding="ascii")
        temporary.replace(target)

    async def run(self) -> None:
        with exclusive_worker_lock(self.settings.video_temp_dir):
            heartbeat_task = asyncio.create_task(self._heartbeat_loop())
            try:
                while True:
                    try:
                        worked = await self.process_one()
                        if not worked:
                            await asyncio.sleep(self.settings.video_poll_interval_seconds)
                    except asyncio.CancelledError:
                        raise
                    except PyMongoError:
                        logger.error("video_worker_database_failure")
                        await asyncio.sleep(self.settings.video_poll_interval_seconds)
            finally:
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass

    async def _heartbeat_loop(self) -> None:
        while True:
            try:
                await self.heartbeat()
                await self.expire_jobs()
            except OSError:
                logger.error("video_worker_heartbeat_failure")
            except PyMongoError:
                logger.error("video_worker_database_failure")
            await asyncio.sleep(5)


async def serve() -> None:
    settings = VideoWorkerSettings()
    retained_environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"SystemRoot", "WINDIR", "PATH", "TEMP", "TMP"}
        or key.startswith("TRUSTGATE_VIDEO_WORKER_")
    }
    os.environ.clear()
    os.environ.update(retained_environment)
    options = {
        "connect": False,
        "serverSelectionTimeoutMS": 1500,
        "timeoutMS": 5000,
        "tls": True,
        "tlsCAFile": str(settings.mongodb_tls_ca_file),
        "tz_aware": True,
    }
    client = AsyncMongoClient(settings.mongodb_uri.get_secret_value(), **options)
    try:
        database = client[settings.mongodb_database]
        jobs = database["video_worker_jobs"]
        queue_state = database["video_queue_state"]
        await jobs.find_one({}, projection={"_id": 1})
        await queue_state.find_one({"_id": "global"}, projection={"_id": 1})
        for restricted_collection in ("video_jobs", "incidents"):
            try:
                await database[restricted_collection].find_one({}, projection={"_id": 1})
            except OperationFailure as error:
                if error.code != 13:
                    raise
            else:
                raise RuntimeError(f"The video worker user can read {restricted_collection}.")
        settings.video_temp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        scanner = Scanner(settings.scam_model_path)
        analyzer = AudioAnalyzer(settings, scanner)
        await VideoJobWorker(jobs, settings, analyzer, queue_state=queue_state).run()
    finally:
        await client.close()


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass
