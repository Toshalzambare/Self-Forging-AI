"""Short, human-readable, user-associated Conversation/Session ID helpers."""
import re
import secrets
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,120}$")


def is_valid_session_id(val: Any) -> bool:
    """Validate both new short user-scoped IDs (e.g. 'toshal-a8f31c2b') and legacy UUIDs."""
    return bool(val and _SESSION_ID_RE.match(str(val)))


def is_valid_uuid(val: Any) -> bool:
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def format_short_session_id(username: str) -> str:
    """Generate a short, readable, user-associated ID like 'toshal-a8f31c2b'."""
    slug = re.sub(r"[^a-z0-9]+", "-", (username or "user").lower()).strip("-")[:14] or "user"
    return f"{slug}-{secrets.token_hex(4)}"


async def generate_user_conversation_id(db: AsyncSession, user_id: str) -> str:
    """Resolve user's username and build a short, user-associated conversation ID."""
    from registry.models import User

    username = "user"
    if is_valid_uuid(user_id):
        res = await db.execute(select(User.username).where(User.id == user_id))
        found = res.scalar_one_or_none()
        if found:
            username = found
    return format_short_session_id(username)
