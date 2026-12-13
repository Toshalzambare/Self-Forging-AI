"""
Unit and integration tests for tool-generated downloadable files:
1. extract_generated_files parses valid files and compacts LLM payload.
2. GeneratedFileService enforces filename sanitization, size limits, and tenant isolation.
3. GET /api/conversations/{id}/files/{file_id}/download enforces auth and cross-tenant 404.
4. handle_runtime_execution persists generated_files into forge_data.
"""
import os
import sys
import uuid
import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import ASGITransport, AsyncClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from langchain_core.messages import AIMessage
from main import app
from auth.security import create_access_token, hash_password
from conversation.service import ConversationService
from storage.generated_files import extract_generated_files, GeneratedFileService
from agents.nodes.runtime_exec import handle_runtime_execution
from registry.database import get_db, engine
from registry.repository import RegistryRepository


@pytest_asyncio.fixture(autouse=True)
async def cleanup_db():
    yield
    await engine.dispose()


def test_extract_generated_files_decodes_base64_in_content_field():
    """Verify binary files (.xlsx/.zip/.pdf) Base64-encoded inside 'content' decode to raw bytes."""
    import base64
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
    raw_zip = buf.getvalue()
    b64_str = base64.b64encode(raw_zip).decode("ascii")

    files, _ = extract_generated_files({
        "generated_files": [{
            "filename": "random_data.xlsx",
            "content": b64_str,
            "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }]
    })
    assert len(files) == 1
    assert files[0]["data_bytes"] == raw_zip
    assert files[0]["data_bytes"][:2] == b"PK"


def test_extract_generated_files_top_level_xlsx_base64():
    """Verify legacy/custom tools returning top-level filename + xlsx_base64 are extracted cleanly."""
    import base64
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
    raw_zip = buf.getvalue()
    b64_str = base64.b64encode(raw_zip).decode("ascii")

    files, compact = extract_generated_files({
        "filename": "random_data.xlsx",
        "row_count": 10,
        "xlsx_base64": b64_str,
    })
    assert len(files) == 1
    assert files[0]["filename"] == "random_data.xlsx"
    assert files[0]["data_bytes"] == raw_zip
    assert "xlsx_base64" not in compact
    assert "random_data.xlsx" in compact["downloadable_files_ready"][0]


def test_extract_generated_files_compacts_result():
    raw_result = {
        "status": "ok",
        "rows": 2,
        "generated_files": [
            {"filename": "../../evil/report.csv", "content": "a,b\n1,2\n", "mime_type": "text/csv"},
        ],
    }
    files, compact = extract_generated_files(raw_result)
    assert len(files) == 1
    assert files[0]["filename"] == "report.csv"
    assert files[0]["content_type"] == "text/csv"
    assert files[0]["data_bytes"] == b"a,b\n1,2\n"
    assert "generated_files" not in compact
    assert "report.csv" in compact["downloadable_files_ready"][0]


@pytest.mark.asyncio
async def test_generated_file_download_endpoint_and_tenant_isolation():
    async with get_db() as db:
        user_a = await RegistryRepository.create_user(
            db, email=f"gf_a_{uuid.uuid4().hex[:6]}@example.com",
            username=f"gf_a_{uuid.uuid4().hex[:6]}", password_hash=hash_password("Pass123!"),
        )
        user_b = await RegistryRepository.create_user(
            db, email=f"gf_b_{uuid.uuid4().hex[:6]}@example.com",
            username=f"gf_b_{uuid.uuid4().hex[:6]}", password_hash=hash_password("Pass123!"),
        )
        conv = await ConversationService.create_conversation(db, str(user_a.id), "File Gen Chat")
        saved = await GeneratedFileService.save_files(
            db,
            user_id=str(user_a.id),
            conversation_id=str(conv.id),
            files=[{
                "filename": "schedule.csv",
                "content_type": "text/csv",
                "data_bytes": b"month,payment\n1,500\n",
                "size_bytes": 19,
            }],
        )
        file_id = saved[0]["id"]
        download_url = saved[0]["download_url"]
        uid_a, uid_b = str(user_a.id), str(user_b.id)
        email_a, email_b = user_a.email, user_b.email

    token_a = create_access_token(uid_a, email_a)
    token_b = create_access_token(uid_b, email_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Owner download succeeds
        resp_ok = await client.get(download_url, headers={"Authorization": f"Bearer {token_a}"})
        assert resp_ok.status_code == 200
        assert resp_ok.content == b"month,payment\n1,500\n"
        assert 'filename="schedule.csv"' in resp_ok.headers.get("content-disposition", "")

        # Cross-tenant download returns 404
        resp_forbidden = await client.get(download_url, headers={"Authorization": f"Bearer {token_b}"})
        assert resp_forbidden.status_code == 404


@pytest.mark.asyncio
async def test_runtime_exec_persists_generated_files_into_forge_data():
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(return_value=AIMessage(content="Generated summary.csv for you. [[tool:csv_tool]]"))
    saved_meta = [{
        "id": "file-123",
        "filename": "summary.csv",
        "content_type": "text/csv",
        "size_bytes": 14,
        "download_url": "/api/conversations/conv-1/files/file-123/download",
    }]

    with patch("agents.nodes.runtime_exec.execute_tool", AsyncMock(return_value={
             "success": True,
             "result": {"generated_files": [{"filename": "summary.csv", "content": "x,y\n1,2"}]},
             "execution_time_ms": 2.1,
         })), \
         patch("agents.nodes.runtime_exec.persist_tool_generated_files", AsyncMock(return_value=(saved_meta, {"downloadable_files_ready": ["summary.csv (7 bytes)"]}))), \
         patch("agents.nodes.runtime_exec.llm", mock_llm), \
         patch("agents.nodes.runtime_exec.emit_agent_event", AsyncMock()):
        out = await handle_runtime_execution({
            "registered_tool_id": "csv_tool",
            "tool_arguments": {"rows": 1},
            "generated_schema": {"type": "object", "properties": {"rows": {"type": "integer"}}},
            "task": "generate csv",
            "user_id": "u-1",
            "session_id": "conv-1",
        })

    forge_data = out["messages"][0].additional_kwargs["forge_data"]
    assert forge_data["generated_files"] == saved_meta


@pytest.mark.asyncio
async def test_short_user_scoped_conversation_id_and_minio_temp_down_cleanup():
    """Verify short user-associated session IDs, MinIO temp_down/<user>/<conv>/<file>, and 24h TTL cleanup."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import select
    from registry.models import GeneratedFile
    from storage.temp_cleanup import cleanup_expired_temp_downloads
    from storage.service import delete_objects

    async with get_db() as db:
        user = await RegistryRepository.create_user(
            db, email=f"toshal_{uuid.uuid4().hex[:6]}@example.com",
            username=f"toshal_{uuid.uuid4().hex[:4]}", password_hash=hash_password("Pass123!"),
        )
        conv = await ConversationService.create_conversation(db, str(user.id), "Short ID Test")
        assert conv.id.startswith("toshal-")
        assert len(conv.id) < 25

        saved = await GeneratedFileService.save_files(
            db,
            user_id=str(user.id),
            conversation_id=conv.id,
            files=[{
                "filename": "report.csv",
                "content_type": "text/csv",
                "data_bytes": b"col\nval\n",
                "size_bytes": 8,
            }],
        )
        file_id = saved[0]["id"]
        s3_key = saved[0]["s3_key"]
        assert s3_key is not None
        assert s3_key.startswith(f"temp_down/toshal")
        assert f"/{conv.id}/" in s3_key
        assert s3_key.endswith("_report.csv")

        rec = (await db.execute(select(GeneratedFile).where(GeneratedFile.id == file_id))).scalar_one()
        raw_bytes = await GeneratedFileService.get_file_bytes(rec)
        assert raw_bytes == b"col\nval\n"

    # Mock list_objects_with_meta with 1 expired (30h old) and 1 fresh (1h old) object
    now = datetime.now(timezone.utc)
    fake_objects = [
        {"Key": "temp_down/user/old_conv/old.xlsx", "LastModified": now - timedelta(hours=30)},
        {"Key": s3_key, "LastModified": now - timedelta(hours=1)},
    ]
    deleted_batches = []
    with patch("storage.temp_cleanup.list_objects_with_meta", return_value=fake_objects), \
         patch("storage.temp_cleanup.delete_objects", side_effect=lambda b, k: deleted_batches.extend(k) or len(k)):
        res = await cleanup_expired_temp_downloads(ttl_hours=24, prefix="temp_down/")

    assert deleted_batches == ["temp_down/user/old_conv/old.xlsx"]
    assert res["deleted_minio"] == 1

    # Clean up test file from live MinIO
    if s3_key:
        delete_objects("user-documents", [s3_key])
