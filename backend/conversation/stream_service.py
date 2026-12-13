"""
Streaming Conversation Service.
Executes the LangGraph agent pipeline and streams real-time lifecycle transitions
and word-by-word token chunks over Server-Sent Events (SSE).
"""
import asyncio
import logging
import uuid
from typing import AsyncGenerator, Optional, List, Dict, Any

from langchain_core.messages import HumanMessage, AIMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents.graph import build_graph
from conversation.service import ConversationService
from conversation.attachment_service import AttachmentService
from conversation.sse_stream import format_sse, RecordingEventQueue, build_persisted_forge_data
from observability.events import (
    register_session_listener,
    unregister_session_listener,
    set_request_context,
    clear_request_context,
    AgentLifecycleEvent,
)
from registry.database import get_db
from registry.models import Message
from settings.models_router import get_user_selected_model
from settings.response_config_router import resolve_user_response_settings

logger = logging.getLogger(__name__)

# Compile graph singleton
_graph = None
_ACTIVE_PIPELINE_TASKS: Dict[str, asyncio.Task] = {}


def is_conversation_running(conversation_id: str) -> bool:
    """Return True if a background agent pipeline task is currently executing for this session."""
    t = _ACTIVE_PIPELINE_TASKS.get(str(conversation_id))
    return bool(t and not t.done())


def get_agent_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


async def stream_conversation_events(
    conversation_id: str,
    user_prompt: str,
    user_id: str,
    model: Optional[str] = None,
    attachment_ids: Optional[List[str]] = None,
    max_tokens: Optional[int] = None,
    detail_level: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Executes the LangGraph agent workflow for a user message while streaming
    live lifecycle events and final response tokens over Server-Sent Events (SSE).
    Persists messages to PostgreSQL upon completion.
    """
    queue = RecordingEventQueue()
    register_session_listener(conversation_id, queue)
    graph = get_agent_graph()

    # 1. Setup DB state, persist user message, and build context
    async with get_db() as db:
        conv = await ConversationService.get_conversation(db, conversation_id, user_id)
        if not conv:
            yield format_sse("error", {"detail": "Conversation not found or access denied."})
            unregister_session_listener(conversation_id, queue)
            return

        # Retrieve attachments first so we can bind newly sent files onto the user prompt
        raw_attachments = await AttachmentService.list_attachments(db, conversation_id, user_id)
        doc_blocks: List[str] = []
        att_list: List[Dict[str, Any]] = []
        remaining_budget = 32000
        for a in raw_attachments:
            extracted = a.extracted_text.strip() if a.extracted_text else ""
            att_list.append({
                "id": str(a.id),
                "filename": a.filename,
                "content_type": a.content_type,
                "size_bytes": a.size_bytes,
                "created_at": a.created_at.isoformat() if a.created_at else None,
                "snippet": extracted[:2000] if extracted else "",
            })
            if remaining_budget > 0 and extracted:
                snippet = extracted[:min(8000, remaining_budget)]
                remaining_budget -= len(snippet)
                doc_blocks.append(f"=== ATTACHED FILE: {a.filename} ===\n{snippet}\n=== END OF FILE ===")

        sent_id_set = {str(aid) for aid in (attachment_ids or [])}
        sent_atts = [a for a in att_list if a["id"] in sent_id_set] if sent_id_set else []

        # Persist user message with any attachments sent alongside this prompt
        await ConversationService.add_message(
            db,
            conversation_id=conversation_id,
            role="user",
            content=user_prompt,
            forge_data={"attachments": sent_atts} if sent_atts else None,
        )

        document_context = "\n\n".join(doc_blocks)

        # Load prior conversation history
        stmt_msgs = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(20)
        )
        res_msgs = await db.execute(stmt_msgs)
        prior_msgs = list(reversed(res_msgs.scalars().all()))
        history_messages = []
        for m in prior_msgs:
            if m.role == "assistant":
                history_messages.append(AIMessage(content=m.content))
            elif m.role == "user":
                history_messages.append(HumanMessage(content=m.content))
        if not history_messages:
            history_messages = [HumanMessage(content=user_prompt)]

    request_id = str(uuid.uuid4())
    ctx_token = set_request_context(request_id, user_prompt[:140])

    # 2. Token callback for real-time streaming
    async def on_token_chunk(chunk: str):
        if chunk:
            await queue.put({"type": "token", "payload": {"chunk": chunk}})

    _, eff_max_tokens, eff_detail_tier = resolve_user_response_settings(
        user_id=user_id, override_detail=detail_level, override_max_tokens=max_tokens
    )
    initial_state = {
        "messages": history_messages,
        "task": user_prompt,
        "model": (model or get_user_selected_model(user_id) or "").strip(),
        "response_max_tokens": eff_max_tokens,
        "response_detail_level": eff_detail_tier,
        "missing_capability": "",
        "generated_code": "",
        "generated_schema": {},
        "adversarial_tests": "",
        "tool_arguments": {},
        "sandbox_results": "",
        "tests_passed": False,
        "repair_attempts": 0,
        "documentation_context": "",
        "document_context": document_context,
        "attachments": att_list,
        "user_id": str(user_id),
        "session_id": str(conversation_id),
        "request_id": request_id,
        "is_registered": False,
        "registered_tool_id": "",
        "registered_tool_name": "",
        "token_callback": on_token_chunk,
    }

    # 3. Background runner for agent execution
    async def run_pipeline():
        try:
            final_state = await graph.ainvoke(initial_state)
            messages = final_state.get("messages", [])
            reply = ""
            for m in reversed(messages):
                content = m.content if hasattr(m, "content") else m.get("content", "")
                role = m.type if hasattr(m, "type") else m.get("role", "")
                if role in ("ai", "assistant"):
                    reply = content
                    break
            if not reply and messages:
                last = messages[-1]
                reply = last.content if hasattr(last, "content") else last.get("content", "")

            # Compile, persist assistant message first so disconnect during replay never drops reply
            raw_forge_data = None
            for m in reversed(messages):
                kwargs = getattr(m, "additional_kwargs", {}) or {}
                if "forge_data" in kwargs:
                    raw_forge_data = kwargs["forge_data"]
                    break

            forge_data = build_persisted_forge_data(final_state, raw_forge_data, queue, att_list)

            async with get_db() as db_session:
                saved_msg = await ConversationService.add_message(
                    db_session,
                    conversation_id=conversation_id,
                    role="assistant",
                    content=reply or "Task executed successfully.",
                    forge_data=forge_data,
                )
                msg_id = str(saved_msg.id)

            # Fallback token streaming if reply was returned without streaming tokens
            if reply and not queue.has_tokens:
                words = reply.split(" ")
                for idx, w in enumerate(words):
                    piece = w if idx == len(words) - 1 else f"{w} "
                    await queue.put({"type": "token", "payload": {"chunk": piece}})
                    await asyncio.sleep(0.015)

            await queue.put({
                "type": "done",
                "payload": {
                    "message_id": msg_id,
                    "reply": reply,
                    "forge_data": forge_data,
                    "conversation_id": conversation_id,
                }
            })
        except Exception as e:
            logger.exception("Streaming pipeline execution failed: %s", str(e))
            await queue.put({"type": "error", "payload": {"detail": f"Execution error: {str(e)}"}})

    pipeline_task = asyncio.create_task(run_pipeline())
    cid_key = str(conversation_id)
    _ACTIVE_PIPELINE_TASKS[cid_key] = pipeline_task
    pipeline_task.add_done_callback(
        lambda t, k=cid_key: _ACTIVE_PIPELINE_TASKS.pop(k, None)
        if _ACTIVE_PIPELINE_TASKS.get(k) is t
        else None
    )

    # 4. Stream consumer yielding SSE frames
    try:
        while True:
            item = await queue.get()
            event_type = item.get("type")
            payload = item.get("payload")

            if event_type in ("lifecycle", "thinking", "activity", "token"):
                yield format_sse(event_type, payload)
            elif event_type in ("done", "error"):
                yield format_sse(event_type, payload)
                break
    finally:
        unregister_session_listener(conversation_id, queue)
        # Keep background pipeline_task running so navigating away completes & persists to DB
        clear_request_context(ctx_token)
