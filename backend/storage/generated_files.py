"""
Generated File Service: Saves tool-generated artifacts into MinIO (`temp_down/user/conv_id/file`)
with PostgreSQL metadata tracking, fallback persistence, and tenant-isolated downloads.
"""
import asyncio
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import config
from registry.database import get_db
from registry.models import Conversation, GeneratedFile, User
from registry.session_id import is_valid_session_id, is_valid_uuid
from storage.file_extractor_helper import extract_generated_files
from storage.service import download_file, upload_temp_download

logger = logging.getLogger(__name__)
is_valid_conversation_id = is_valid_session_id
_is_valid_uuid = is_valid_uuid


class GeneratedFileService:
    """Tenant-isolated CRUD + MinIO storage for tool-generated downloadable files."""

    @staticmethod
    async def save_files(
        db: AsyncSession,
        user_id: str,
        conversation_id: str,
        files: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        if not files or not _is_valid_uuid(user_id) or not is_valid_conversation_id(conversation_id):
            return []

        conv_res = await db.execute(
            select(Conversation.id).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        )
        if not conv_res.scalar_one_or_none():
            return []

        user_name = (await db.execute(select(User.username).where(User.id == user_id))).scalar_one_or_none() or "user"
        safe_user = re.sub(r"[^a-zA-Z0-9_-]", "_", user_name.lower())[:24]
        user_segment = f"{safe_user}_{str(user_id)[:6]}"

        saved_meta: List[Dict[str, Any]] = []
        now = datetime.now(timezone.utc)
        for f in files:
            file_id = str(uuid.uuid4())
            s3_key: Optional[str] = None
            db_bytes: Optional[bytes] = None
            try:
                s3_key = await asyncio.to_thread(
                    upload_temp_download,
                    user_segment,
                    str(conversation_id),
                    file_id,
                    f["filename"],
                    f["data_bytes"],
                    f["content_type"],
                )
            except Exception as exc:
                logger.warning("MinIO temp_down upload unavailable (%s); storing bytes in DB fallback.", exc)
                db_bytes = f["data_bytes"]

            rec = GeneratedFile(
                id=file_id,
                conversation_id=str(conversation_id),
                user_id=user_id,
                filename=f["filename"],
                content_type=f["content_type"],
                size_bytes=f["size_bytes"],
                s3_key=s3_key,
                content_bytes=db_bytes,
                created_at=now,
            )
            db.add(rec)
            saved_meta.append({
                "id": file_id,
                "filename": f["filename"],
                "content_type": f["content_type"],
                "size_bytes": f["size_bytes"],
                "s3_key": s3_key,
                "download_url": f"/api/conversations/{conversation_id}/files/{file_id}/download",
            })
        await db.flush()
        return saved_meta

    @staticmethod
    async def get_file(
        db: AsyncSession,
        conversation_id: str,
        file_id: str,
        user_id: str,
    ) -> Optional[GeneratedFile]:
        if not (is_valid_conversation_id(conversation_id) and _is_valid_uuid(file_id) and _is_valid_uuid(user_id)):
            return None
        res = await db.execute(
            select(GeneratedFile).where(
                GeneratedFile.id == file_id,
                GeneratedFile.conversation_id == conversation_id,
                GeneratedFile.user_id == user_id,
            )
        )
        return res.scalar_one_or_none()

    @staticmethod
    async def get_file_bytes(record: GeneratedFile) -> Optional[bytes]:
        if record.s3_key:
            try:
                return await asyncio.to_thread(download_file, config.MINIO_BUCKET_DOCS, record.s3_key)
            except Exception as exc:
                logger.warning("MinIO download failed for '%s': %s", record.s3_key, exc)
        return record.content_bytes


async def persist_tool_generated_files(
    user_id: Optional[str],
    conversation_id: Optional[str],
    tool_result: Any,
) -> Tuple[List[Dict[str, Any]], Any]:
    """Extract and persist any tool-generated files safely without breaking execution."""
    raw_files, compact_result = extract_generated_files(tool_result)
    if not raw_files or not user_id or not conversation_id:
        return [], compact_result

    try:
        async with get_db() as db:
            saved = await GeneratedFileService.save_files(
                db=db,
                user_id=str(user_id),
                conversation_id=str(conversation_id),
                files=raw_files,
            )
            return saved, compact_result
    except Exception as exc:
        logger.warning("Failed persisting generated files: %s", exc)
        return [], compact_result
