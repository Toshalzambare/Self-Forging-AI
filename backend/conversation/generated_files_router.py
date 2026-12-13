"""
Generated File Download Router: Authenticated tenant-isolated download endpoint
for files produced by forged tools during conversations.
"""
import re
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import get_current_user
from storage.generated_files import GeneratedFileService
from registry.database import get_db_session
from registry.models import User

router = APIRouter(prefix="/api/conversations", tags=["generated-files"])


@router.get("/{conversation_id}/files/{file_id}/download")
async def download_generated_file(
    conversation_id: str,
    file_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Download a tool-generated artifact belonging to the authenticated user."""
    record = await GeneratedFileService.get_file(
        db=db,
        conversation_id=conversation_id,
        file_id=file_id,
        user_id=str(current_user.id),
    )
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generated file not found or access denied.",
        )

    data_bytes = await GeneratedFileService.get_file_bytes(record)
    if data_bytes is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generated file expired or is no longer available.",
        )

    safe_name = re.sub(r'[^a-zA-Z0-9._\-]', '_', record.filename or "download.txt")
    return Response(
        content=data_bytes,
        media_type=record.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
