from __future__ import annotations

import asyncio
import os
import re
import shutil
import time
from datetime import timedelta
from pathlib import Path

from bson import ObjectId
from pymongo import AsyncMongoClient
from pymongo.errors import OperationFailure

from app.analysis.video.storage import ensure_video_directory
from app.analysis.video.worker_config import VideoWorkerSettings
from app.core.logging import logger
from app.security.tokens import now_utc

ORPHAN_INPUT_AGE_SECONDS = 3600
TEMP_DIRECTORY_AGE_SECONDS = 3600
JOB_FILENAME = re.compile(r"^([a-f0-9]{24})\.(?:mp4|mov|webm|avi|mkv)$")
AUDIO_FILENAME = re.compile(r"^\.([a-f0-9]{24}\.)?audio-[a-f0-9]{32}\.wav$")
UPLOAD_DIRECTORY = re.compile(r"^trustgate-video-[A-Za-z0-9_-]{8,}$")
TERMINAL_STATES = {"ready", "failed", "cancelled", "completed"}


async def _decrement_queued(queue_state, session) -> None:
    updated = await queue_state.update_one(
        {"_id": "global", "queued_count": {"$gt": 0}},
        {"$inc": {"queued_count": -1}},
        session=session,
    )
    if updated.modified_count != 1:
        raise RuntimeError("Video queue capacity state is inconsistent.")


async def _transaction(jobs, operation):
    async with jobs.database.client.start_session() as session:
        return await session.with_transaction(operation)


def _remove_job_input(root: Path, job: dict) -> None:
    extension = job.get("extension")
    identifier = job.get("_id")
    if extension not in {".mp4", ".mov", ".webm", ".avi", ".mkv"} or not isinstance(
        identifier, ObjectId
    ):
        return
    directory = _jobs_directory(root)
    if directory is None:
        return
    path = directory / f"{identifier}{extension}"
    if path.is_symlink() or not path.is_file():
        return
    try:
        if path.resolve(strict=True).parent == directory:
            path.unlink(missing_ok=True)
    except OSError:
        logger.warning("video_job_input_cleanup_failed")


async def expire_stale_jobs(jobs, queue_state, root: Path) -> int:
    instant = now_utc()
    expired = await jobs.find(
        {
            "$or": [
                {"status": "queued", "queue_expires_at": {"$lte": instant}},
                {"status": "running", "lease_until": {"$lte": instant}},
            ]
        },
        projection={"_id": 1, "status": 1, "worker_id": 1, "extension": 1},
    ).to_list(length=100)
    count = 0
    for job in expired:
        predicate = {"_id": job["_id"], "status": job["status"]}
        if job["status"] == "queued":
            predicate["queue_expires_at"] = {"$lte": instant}
        else:
            predicate["lease_until"] = {"$lte": instant}
            predicate["worker_id"] = job.get("worker_id")

        async def expire(session):
            updated = await jobs.update_one(
                predicate,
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
            if updated.modified_count:
                if job["status"] == "queued":
                    await _decrement_queued(queue_state, session)
                return True
            return False

        if await _transaction(jobs, expire):
            count += 1
            _remove_job_input(root, job)
    return count


async def _safe_job_state(jobs, job_id: ObjectId) -> dict | None:
    return await jobs.find_one(
        {"_id": job_id},
        projection={"status": 1, "queue_expires_at": 1, "lease_until": 1},
    )


def _jobs_directory(root: Path) -> Path | None:
    if root.is_symlink() or not root.is_dir():
        return None
    directory = root / "jobs"
    if directory.is_symlink() or not directory.is_dir():
        return None
    resolved_root = root.resolve()
    resolved = directory.resolve()
    if resolved != resolved_root / "jobs":
        return None
    return resolved


async def cleanup_media_files(
    jobs, root: Path, audio_scratch_path: Path | None = None
) -> dict[str, int]:
    removed = {
        "job_inputs": 0,
        "audio_files": 0,
        "upload_directories": 0,
        "audio_scratch_directories": 0,
    }
    instant = time.time()
    database_now = now_utc()
    jobs_dir = _jobs_directory(root)
    if jobs_dir is not None:
        for path in jobs_dir.iterdir():
            if path.is_symlink() or not path.is_file():
                continue
            try:
                resolved = path.resolve(strict=True)
                if resolved.parent != jobs_dir:
                    continue
                age = instant - path.stat().st_mtime
                if age < 0:
                    continue
                job_match = JOB_FILENAME.fullmatch(path.name)
                audio_match = AUDIO_FILENAME.fullmatch(path.name)
                if job_match:
                    job = await _safe_job_state(jobs, ObjectId(job_match.group(1)))
                    if job is None:
                        remove = age >= ORPHAN_INPUT_AGE_SECONDS
                    elif job.get("status") in TERMINAL_STATES:
                        remove = True
                    elif job.get("status") == "queued":
                        remove = (
                            job.get("queue_expires_at", database_now + timedelta(days=1))
                            <= database_now
                        )
                    elif job.get("status") == "running":
                        remove = (
                            job.get("lease_until", database_now + timedelta(days=1)) <= database_now
                        )
                    else:
                        remove = False
                    if remove:
                        path.unlink(missing_ok=True)
                        removed["job_inputs"] += 1
                elif audio_match and age >= ORPHAN_INPUT_AGE_SECONDS:
                    job_hint = audio_match.group(1)
                    if job_hint:
                        job = await _safe_job_state(jobs, ObjectId(job_hint))
                        if job and job.get("status") in {"queued", "running"}:
                            continue
                    path.unlink(missing_ok=True)
                    removed["audio_files"] += 1
            except OSError:
                logger.warning("video_job_input_cleanup_failed")
    if root.is_symlink() or not root.is_dir():
        return removed
    resolved_root = root.resolve()
    for path in root.iterdir():
        if path.is_symlink() or not path.is_dir() or not UPLOAD_DIRECTORY.fullmatch(path.name):
            continue
        try:
            resolved = path.resolve(strict=True)
            if resolved.parent != resolved_root:
                continue
            age = instant - path.stat().st_mtime
            if age >= TEMP_DIRECTORY_AGE_SECONDS:
                shutil.rmtree(path)
                removed["upload_directories"] += 1
        except OSError:
            logger.warning("video_upload_cleanup_failed")
    if audio_scratch_path is not None:
        removed["audio_scratch_directories"] = _cleanup_audio_scratch(audio_scratch_path, instant)
    return removed


def _cleanup_audio_scratch(root: Path, instant: float) -> int:
    if root.is_symlink() or not root.is_dir():
        return 0
    resolved_root = root.resolve()
    removed = 0
    for path in root.iterdir():
        if (
            path.is_symlink()
            or not path.is_dir()
            or not re.fullmatch(r"(?:decode|video-audio)-[A-Za-z0-9_-]{8,}", path.name)
        ):
            continue
        try:
            if path.resolve(strict=True).parent != resolved_root:
                continue
            if instant - path.stat().st_mtime >= TEMP_DIRECTORY_AGE_SECONDS:
                shutil.rmtree(path)
                removed += 1
        except OSError:
            logger.warning("video_audio_scratch_cleanup_failed")
    return removed


async def reconcile_queue_count(jobs, queue_state) -> int:
    async def reconcile(session):
        count = await jobs.count_documents({"status": "queued"}, session=session)
        result = await queue_state.update_one(
            {"_id": "global"},
            {"$set": {"queued_count": count}},
            session=session,
        )
        if result.matched_count != 1:
            raise RuntimeError("Video queue state is unavailable.")
        return count

    return await _transaction(jobs, reconcile)


class VideoCleanupService:
    def __init__(self, jobs, queue_state, settings: VideoWorkerSettings):
        self.jobs = jobs
        self.queue_state = queue_state
        self.settings = settings

    async def run_once(self) -> dict[str, int]:
        ensure_video_directory(
            self.settings.video_temp_dir,
            shared_group=self.settings.video_shared_storage,
        )
        expired = await expire_stale_jobs(self.jobs, self.queue_state, self.settings.video_temp_dir)
        queue_size = await reconcile_queue_count(self.jobs, self.queue_state)
        removed = await cleanup_media_files(
            self.jobs, self.settings.video_temp_dir, self.settings.audio_scratch_path
        )
        return {"expired_jobs": expired, "queued_jobs": queue_size, **removed}


async def serve_once() -> dict[str, int]:
    settings = VideoWorkerSettings()
    mongo_uri = settings.mongodb_uri.get_secret_value()
    retained_environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"SystemRoot", "WINDIR", "PATH", "TEMP", "TMP"}
    }
    os.environ.clear()
    os.environ.update(retained_environment)
    client = AsyncMongoClient(
        mongo_uri,
        connect=False,
        serverSelectionTimeoutMS=1500,
        timeoutMS=5000,
        tls=True,
        tlsCAFile=str(settings.mongodb_tls_ca_file),
        tz_aware=True,
    )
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
                raise RuntimeError(f"The cleanup user can read {restricted_collection}.")
        return await VideoCleanupService(jobs, queue_state, settings).run_once()
    finally:
        await client.close()


async def main() -> None:
    result = await serve_once()
    logger.info("video_cleanup_completed", **result)


if __name__ == "__main__":
    asyncio.run(main())
