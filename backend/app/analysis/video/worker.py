from __future__ import annotations

import asyncio
import os
import time
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import anyio
from anyio import to_process
from bson import ObjectId
from pymongo import AsyncMongoClient, ReturnDocument
from pymongo.errors import OperationFailure, PyMongoError

from app.analysis.scanner import Scanner
from app.analysis.video.cleanup import cleanup_media_files, expire_stale_jobs
from app.analysis.video.media import MediaToolError
from app.analysis.video.pipeline import run_video_pipeline
from app.analysis.video.storage import ensure_video_directory
from app.analysis.video.validation import VideoRejected, inspect_video_file
from app.analysis.video.worker_config import VideoWorkerSettings
from app.core.logging import logger
from app.security.tokens import now_utc
from app.services.audio_analysis import AudioAnalyzer

SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".webm", ".avi", ".mkv"}
HEARTBEAT_STALE_SECONDS = 15


@contextmanager
def exclusive_worker_lock(directory: Path, *, shared_group: bool = False):
    ensure_video_directory(directory, shared_group=shared_group)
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


def _process_video_upload(
    source_text: str,
    filename: str,
    content_type: str,
    size_bytes: int,
    timeout_seconds: float,
    settings_values: dict,
) -> dict:
    """Run all untrusted decoding in a cancellable child process without DB credentials."""
    from types import SimpleNamespace

    source = Path(source_text)
    settings = SimpleNamespace(**settings_values)
    deadline = time.monotonic() + timeout_seconds
    try:
        validated = inspect_video_file(
            source,
            settings,
            filename=filename,
            content_type=content_type,
            deadline=deadline,
        )
        analyzer = None
        if settings.enable_audio_analysis:
            ensure_video_directory(
                settings.audio_scratch_path, shared_group=settings.video_shared_storage
            )
            analyzer = AudioAnalyzer(settings, Scanner(settings.scam_model_path))
        result = run_video_pipeline(
            source,
            validated.probe,
            size_bytes,
            settings,
            analyzer,
            deadline=deadline,
        )
        return {"status": "ready", "result": result}
    except VideoRejected as issue:
        return {"status": "failed", "error_code": issue.code}
    except MediaToolError as issue:
        return {"status": "failed", "error_code": issue.code}
    except OSError:
        return {"status": "failed", "error_code": "worker_storage_unavailable"}
    except Exception:
        return {"status": "failed", "error_code": "processing_failed"}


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
        self.queue_state = (
            queue_state if queue_state is not None else jobs.database[f"{prefix}video_queue_state"]
        )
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
        return await expire_stale_jobs(self.jobs, self.queue_state, self.settings.video_temp_dir)

    def _analysis_settings(self) -> dict:
        fields = (
            "video_max_upload_bytes",
            "video_max_duration_seconds",
            "video_max_width",
            "video_max_height",
            "video_max_sampled_frames",
            "video_process_timeout_seconds",
            "ffmpeg_path",
            "ffprobe_path",
            "video_face_model_path",
            "video_deepfake_model_path",
            "scam_model_path",
            "enable_audio_analysis",
            "audio_ffmpeg_path",
            "audio_ffprobe_path",
            "audio_speech_variant",
            "audio_model_path",
            "audio_scratch_path",
            "audio_max_bytes",
            "audio_max_seconds",
            "video_shared_storage",
        )
        return {field: getattr(self.settings, field) for field in fields}

    async def process_one(self) -> bool:
        await self.expire_jobs()
        if time.monotonic() - self.last_cleanup >= 60:
            await self.cleanup_orphans()
            self.last_cleanup = time.monotonic()
        job = await self.claim()
        if job is None:
            return False
        try:
            source = input_path(self.settings, job)
            if source.stat().st_size != job["size_bytes"]:
                raise OSError("Video job input size does not match the admitted upload.")
            remaining = (job["deadline_at"] - now_utc()).total_seconds()
            if remaining <= 0:
                await self._fail(job, "media_timeout")
                return True
            try:
                with anyio.fail_after(remaining):
                    outcome = await to_process.run_sync(
                        _process_video_upload,
                        str(source),
                        f"upload{job['extension']}",
                        job["content_type"],
                        job["size_bytes"],
                        remaining,
                        self._analysis_settings(),
                        cancellable=True,
                    )
            except TimeoutError:
                await self._fail(job, "media_timeout")
                return True
            if outcome.get("status") != "ready" or not isinstance(outcome.get("result"), dict):
                await self._fail(job, outcome.get("error_code", "processing_failed"))
                return True
            saved = await self.jobs.update_one(
                {"_id": job["_id"], "status": "running", "worker_id": self.worker_id},
                {
                    "$set": {
                        "status": "ready",
                        "result": outcome["result"],
                        "updated_at": now_utc(),
                    },
                    "$unset": {"worker_id": "", "lease_until": ""},
                },
            )
            if saved.modified_count:
                self._remove_input(job)
            return True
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
        await cleanup_media_files(
            self.jobs,
            self.settings.video_temp_dir,
            self.settings.audio_scratch_path,
        )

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
        ensure_video_directory(directory, shared_group=self.settings.video_shared_storage)
        target = directory / "worker.heartbeat"
        temporary = directory / f".heartbeat-{self.worker_id}.tmp"
        temporary.write_text(self.worker_id, encoding="ascii")
        temporary.replace(target)

    async def run(self) -> None:
        with exclusive_worker_lock(
            self.settings.video_temp_dir,
            shared_group=self.settings.video_shared_storage,
        ):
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
    mongo_uri = settings.mongodb_uri.get_secret_value()
    retained_environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"SystemRoot", "WINDIR", "PATH", "TEMP", "TMP"}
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
    client = AsyncMongoClient(mongo_uri, **options)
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
        ensure_video_directory(settings.video_temp_dir, shared_group=settings.video_shared_storage)
        await VideoJobWorker(jobs, settings, queue_state=queue_state).run()
    finally:
        await client.close()


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass
