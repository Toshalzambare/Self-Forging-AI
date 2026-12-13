"""
Periodic MinIO Temp Download Cleanup Job:
Runs every 3 hours (configurable) and removes all files in MinIO `temp_down/`
older than 24 hours along with matching expired GeneratedFile rows.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional

from sqlalchemy import delete

from config import config
from registry.database import get_db
from registry.models import GeneratedFile
from storage.service import delete_objects, list_objects_with_meta

logger = logging.getLogger(__name__)
_CLEANUP_TASK: Optional[asyncio.Task] = None


async def cleanup_expired_temp_downloads(
    ttl_hours: Optional[int] = None,
    prefix: Optional[str] = None,
) -> Dict[str, Any]:
    """Delete MinIO temp_down objects and DB records older than ttl_hours (default 24h)."""
    hours = ttl_hours if ttl_hours is not None else config.TEMP_DOWNLOAD_TTL_HOURS
    target_prefix = (prefix if prefix is not None else config.TEMP_DOWNLOAD_PREFIX).lstrip("/")
    if target_prefix and not target_prefix.endswith("/"):
        target_prefix += "/"

    cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
    deleted_minio = 0
    deleted_db = 0

    try:
        objects = await asyncio.to_thread(list_objects_with_meta, config.MINIO_BUCKET_DOCS, target_prefix)
        expired_keys = []
        for obj in objects:
            last_mod = obj.get("LastModified")
            if last_mod is None:
                continue
            if last_mod.tzinfo is None:
                last_mod = last_mod.replace(tzinfo=timezone.utc)
            if last_mod < cutoff and obj.get("Key"):
                expired_keys.append(obj["Key"])

        if expired_keys:
            deleted_minio = await asyncio.to_thread(delete_objects, config.MINIO_BUCKET_DOCS, expired_keys)
    except Exception as exc:
        logger.warning("MinIO temp_down cleanup skipped (%s)", exc)

    try:
        async with get_db() as db:
            res = await db.execute(delete(GeneratedFile).where(GeneratedFile.created_at < cutoff))
            deleted_db = res.rowcount or 0
    except Exception as exc:
        logger.warning("DB expired generated_files cleanup skipped (%s)", exc)

    if deleted_minio or deleted_db:
        logger.info("Temp download cleanup removed %d MinIO objects and %d DB rows (cutoff=%s)", deleted_minio, deleted_db, cutoff.isoformat())

    return {"deleted_minio": deleted_minio, "deleted_db": deleted_db, "cutoff": cutoff.isoformat()}


async def _cleanup_loop(interval_seconds: int) -> None:
    while True:
        try:
            await cleanup_expired_temp_downloads()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Periodic temp cleanup iteration error: %s", exc)
        await asyncio.sleep(interval_seconds)


def start_temp_cleanup_loop() -> None:
    """Start the background 3-hour cleanup scheduler if not already active."""
    global _CLEANUP_TASK
    if _CLEANUP_TASK and not _CLEANUP_TASK.done():
        return
    interval_sec = max(60, int(config.TEMP_DOWNLOAD_CLEANUP_INTERVAL_HOURS) * 3600)
    _CLEANUP_TASK = asyncio.create_task(_cleanup_loop(interval_sec))
    logger.info("Started MinIO temp_down cleanup scheduler (interval=%dh, ttl=%dh)", config.TEMP_DOWNLOAD_CLEANUP_INTERVAL_HOURS, config.TEMP_DOWNLOAD_TTL_HOURS)


async def stop_temp_cleanup_loop() -> None:
    """Stop the background cleanup scheduler cleanly on server shutdown."""
    global _CLEANUP_TASK
    if _CLEANUP_TASK and not _CLEANUP_TASK.done():
        _CLEANUP_TASK.cancel()
        try:
            await _CLEANUP_TASK
        except asyncio.CancelledError:
            pass
    _CLEANUP_TASK = None
