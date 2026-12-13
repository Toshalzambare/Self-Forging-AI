"""
Tests for Thinking & Activity Event Stream Pipeline (Plan 09-01).
Verifies:
1. Emission of `thinking` events during AGENT_THINKING transitions.
2. Emission of `activity` events during code/sandbox transitions.
3. Proper SSE serialization of `event: thinking` and `event: activity`.
4. Inclusion of code, tests, and sandbox logs in forge_data.
"""
import asyncio
import os
import sys
import uuid
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from conversation.sse_stream import format_sse
from observability.events import (
    register_session_listener,
    unregister_session_listener,
    emit_agent_event,
    AgentLifecycleEvent,
)


@pytest.mark.asyncio
async def test_thinking_event_dispatch_to_session_listener():
    """Verify that AGENT_THINKING emits both lifecycle and thinking SSE events."""
    session_id = f"test-sess-{uuid.uuid4().hex[:8]}"
    queue = asyncio.Queue()
    register_session_listener(session_id, queue)

    try:
        with patch("observability.events.connection_manager.broadcast_user", AsyncMock()), \
             patch("observability.events.RegistryRepository.add_log", AsyncMock()):
            await emit_agent_event(
                user_id="user-123",
                session_id=session_id,
                event=AgentLifecycleEvent.AGENT_THINKING,
                status="in_progress",
                summary="Evaluating capabilities and searching tool registry...",
                data={"thought": "User wants to compute prime factors. Checking tool index..."},
            )

        events_received = []
        while not queue.empty():
            events_received.append(queue.get_nowait())

        # Must have received both lifecycle and thinking events
        types = [e["type"] for e in events_received]
        assert "lifecycle" in types
        assert "thinking" in types

        thinking_event = next(e for e in events_received if e["type"] == "thinking")
        assert "User wants to compute prime factors" in thinking_event["payload"]["thought"]

        # Check format_sse serialization
        sse_str = format_sse(thinking_event["type"], thinking_event["payload"])
        assert sse_str.startswith("event: thinking\n")
        assert "User wants to compute prime factors" in sse_str
    finally:
        unregister_session_listener(session_id, queue)


@pytest.mark.asyncio
async def test_activity_event_dispatch_to_session_listener():
    """Verify that sandbox and tool lifecycle events dispatch activity events."""
    session_id = f"test-sess-{uuid.uuid4().hex[:8]}"
    queue = asyncio.Queue()
    register_session_listener(session_id, queue)

    try:
        with patch("observability.events.connection_manager.broadcast_user", AsyncMock()), \
             patch("observability.events.RegistryRepository.add_log", AsyncMock()):
            await emit_agent_event(
                user_id="user-123",
                session_id=session_id,
                event=AgentLifecycleEvent.TOOL_VERIFIED,
                status="success",
                summary="Sandbox test verification passed successfully.",
                data={"logs": "pytest stdout: 3 passed in 0.22s", "tool_id": "factor_prime"},
            )

        events_received = []
        while not queue.empty():
            events_received.append(queue.get_nowait())

        types = [e["type"] for e in events_received]
        assert "lifecycle" in types
        assert "activity" in types

        activity_event = next(e for e in events_received if e["type"] == "activity")
        assert activity_event["payload"]["event"] == "TOOL_VERIFIED"
        assert "pytest stdout" in activity_event["payload"]["data"]["logs"]

        # Check format_sse serialization
        sse_str = format_sse(activity_event["type"], activity_event["payload"])
        assert sse_str.startswith("event: activity\n")
        assert "pytest stdout" in sse_str
    finally:
        unregister_session_listener(session_id, queue)


@pytest.mark.asyncio
async def test_recording_queue_and_persisted_forge_data():
    """Verify RecordingEventQueue records thinking/tokens and builds full forge_data for DB reload."""
    from conversation.sse_stream import RecordingEventQueue, build_persisted_forge_data
    from agents.state import AgentState

    # AgentState must explicitly declare token_callback so LangGraph does not strip it
    assert "token_callback" in AgentState.__annotations__
    assert "registered_tool_name" in AgentState.__annotations__

    q = RecordingEventQueue()
    q.put_nowait({"type": "thinking", "payload": {"thought": "Step 1: Designing tool"}})
    await q.put({"type": "token", "payload": {"chunk": "Hello "}})

    assert q.has_tokens is True
    assert q.thoughts == ["Step 1: Designing tool"]

    persisted = build_persisted_forge_data(
        final_state={
            "generated_code": "def execute(x: int) -> int: return x + 1",
            "generated_schema": {"name": "inc"},
            "adversarial_tests": "def test_inc(): assert True",
            "sandbox_results": "1 passed",
            "tests_passed": True,
            "repair_attempts": 0,
            "registered_tool_id": "uuid-1",
            "registered_tool_name": "inc",
        },
        base_forge_data={"is_tool_forged": True, "tool_id": "uuid-1"},
        queue=q,
        attachments=[{"id": "a1", "filename": "data.csv", "snippet": "col1,col2\n1,2"}],
    )

    assert persisted["thinking_log"] == "Step 1: Designing tool"
    assert persisted["tool_name"] == "inc"
    assert "def execute" in persisted["code"]
    assert persisted["attachments"][0]["filename"] == "data.csv"


@pytest.mark.asyncio
async def test_forge_thought_triggers_thinking_and_activity_events():
    """Verify non-AGENT_THINKING events carrying a 'thought' also emit thinking + activity frames."""
    session_id = f"test-sess-{uuid.uuid4().hex[:8]}"
    queue = asyncio.Queue()
    register_session_listener(session_id, queue)

    try:
        with patch("observability.events.connection_manager.broadcast_user", AsyncMock()), \
             patch("observability.events.RegistryRepository.add_log", AsyncMock()):
            await emit_agent_event(
                user_id="user-123",
                session_id=session_id,
                event=AgentLifecycleEvent.FORGE_STARTED,
                status="in_progress",
                summary="Drafted code",
                data={
                    "tool_name": "loan_risk",
                    "code": "def execute(): return 1",
                    "thought": "Drafted Python logic for loan_risk.",
                },
            )

        events_received = []
        while not queue.empty():
            events_received.append(queue.get_nowait())

        types = {e["type"] for e in events_received}
        assert {"lifecycle", "thinking", "activity"}.issubset(types)
    finally:
        unregister_session_listener(session_id, queue)
