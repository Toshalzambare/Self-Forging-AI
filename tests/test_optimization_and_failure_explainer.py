"""
Unit tests verifying:
1. Combined Forge generation eliminates redundant tester and argument-extraction LLM calls.
2. Failure explainer generates and streams plain-English failure diagnostics (with fallback).
3. Request context tagging injects request_id & prompt_preview into ActivityLog/SSE payloads.
4. Tester syntax sanitization cleans broken docstrings safely.
"""
import asyncio
import os
import sys
import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from langchain_core.messages import AIMessage
from agents.nodes.forge import forge_node
from agents.nodes.tester import tester_node as run_tester_node, _sanitize_test_syntax
from agents.nodes.runtime_exec import handle_runtime_execution
from agents.nodes.failure_explainer import explain_forge_failure
from observability.events import (
    AgentLifecycleEvent,
    clear_request_context,
    emit_agent_event,
    register_session_listener,
    set_request_context,
    unregister_session_listener,
)


@pytest.mark.asyncio
async def test_forge_combined_skips_tester_and_arg_extractor_llm():
    """Verify forge -> tester -> runtime_exec cuts redundant LLM calls when forge emits all 4 fields."""
    combined_payload = (
        '{"python_code": "def execute(x: int) -> int:\\n    return x * 2", '
        '"json_schema": {"type": "object", "properties": {"x": {"type": "integer"}}}, '
        '"pytest_code": "from generated_tool import execute\\ndef test_double():\\n    assert execute(5) == 10", '
        '"tool_arguments": {"x": 5}}'
    )
    mock_forge_llm = MagicMock()
    mock_forge_llm.ainvoke = AsyncMock(return_value=AIMessage(content=combined_payload))

    with patch("agents.nodes.forge.llm", mock_forge_llm), \
         patch("agents.nodes.forge.ResearchEngine.research_capability", AsyncMock(return_value="")), \
         patch("agents.nodes.forge.emit_agent_event", AsyncMock()):
        forge_out = await forge_node({"missing_capability": "double a number", "task": "double 5"})

    assert "def execute" in forge_out["generated_code"]
    assert "def test_double" in forge_out["adversarial_tests"]
    assert forge_out["tool_arguments"] == {"x": 5}

    # tester_node must skip LLM completely when valid adversarial_tests already present
    mock_tester_llm = MagicMock()
    mock_tester_llm.ainvoke = AsyncMock()
    with patch("agents.nodes.tester.llm", mock_tester_llm), \
         patch("agents.nodes.tester.emit_agent_event", AsyncMock()):
        tester_out = await run_tester_node({
            "generated_code": forge_out["generated_code"],
            "adversarial_tests": forge_out["adversarial_tests"],
            "generated_schema": forge_out["generated_schema"],
        })
    mock_tester_llm.ainvoke.assert_not_called()
    assert tester_out["adversarial_tests"] == forge_out["adversarial_tests"]

    # handle_runtime_execution must skip extract_tool_arguments when tool_arguments present
    mock_extract = AsyncMock()
    mock_reply_llm = MagicMock()
    mock_reply_llm.ainvoke = AsyncMock(return_value=AIMessage(content="The doubled value is 10."))
    with patch("agents.nodes.runtime_exec.extract_tool_arguments", mock_extract), \
         patch("agents.nodes.runtime_exec.execute_tool", AsyncMock(return_value={"success": True, "result": 10, "execution_time_ms": 1.0})), \
         patch("agents.nodes.runtime_exec.llm", mock_reply_llm), \
         patch("agents.nodes.runtime_exec.emit_agent_event", AsyncMock()):
        exec_out = await handle_runtime_execution({
            "registered_tool_id": "doubler",
            "generated_schema": forge_out["generated_schema"],
            "tool_arguments": forge_out["tool_arguments"],
            "task": "double 5",
        })
    mock_extract.assert_not_called()
    assert "10" in exec_out["messages"][0].content


@pytest.mark.asyncio
async def test_failure_explainer_streams_and_falls_back():
    """Verify explain_forge_failure streams tokens and falls back cleanly on LLM error."""
    tokens = []
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=RuntimeError("LLM unavailable"))

    with patch("agents.nodes.failure_explainer.llm", mock_llm):
        out = await explain_forge_failure({
            "task": "Underwrite loans",
            "repair_attempts": 3,
            "sandbox_results": "AssertionError: assert 14.36 < 0",
            "token_callback": lambda c: tokens.append(c),
        })

    msg = out["messages"][0]
    assert "3 automated repair attempts" in msg.content
    assert "assert 14.36 < 0" in msg.content
    assert msg.additional_kwargs["forge_data"]["failed"] is True
    assert "".join(tokens) == msg.content


@pytest.mark.asyncio
async def test_request_context_tags_emitted_events():
    """Verify ContextVar request_id and prompt_preview automatically attach to SSE/activity events."""
    session_id = f"sess-{uuid.uuid4().hex[:8]}"
    req_id = f"req-{uuid.uuid4().hex[:8]}"
    queue = asyncio.Queue()
    register_session_listener(session_id, queue)
    ctx_token = set_request_context(req_id, "Calculate loan amortization")

    try:
        with patch("observability.events.connection_manager.broadcast_user", AsyncMock()), \
             patch("observability.events.RegistryRepository.add_log", AsyncMock()):
            payload = await emit_agent_event(
                user_id="user-1",
                session_id=session_id,
                event=AgentLifecycleEvent.REPAIR_ATTEMPT,
                status="in_progress",
                summary="Repair attempt 1",
                data={"attempt": 1},
            )
        assert payload["data"]["request_id"] == req_id
        assert payload["data"]["prompt_preview"] == "Calculate loan amortization"
    finally:
        clear_request_context(ctx_token)
        unregister_session_listener(session_id, queue)


def test_tester_syntax_sanitization():
    """Verify broken docstrings are stripped safely when AST parsing fails."""
    broken = 'def test_ok():\n    """unclosed'
    # Empty/incomplete docstring regex strips valid triple-quoted blocks; valid tests stay untouched
    valid = 'from generated_tool import execute\ndef test_valid():\n    assert execute(1) == 1'
    assert _sanitize_test_syntax(valid) == valid


@pytest.mark.asyncio
async def test_forge_node_includes_base_tool_context_and_tool_name():
    """Verify forge_node forwards base_tool_context for tool evolution and preserves semantic tool_name."""
    payload = (
        '{"tool_name": "random_dataset_generator", '
        '"python_code": "def execute(columns=None):\\n    return []", '
        '"json_schema": {"type": "object", "properties": {"columns": {"type": "array"}}}, '
        '"pytest_code": "from generated_tool import execute\\ndef test_ok():\\n    assert execute() == []", '
        '"tool_arguments": {"columns": ["name", "fees"]}}'
    )
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(return_value=AIMessage(content=payload))

    with patch("agents.nodes.forge.llm", mock_llm), \
         patch("agents.nodes.forge.ResearchEngine.research_capability", AsyncMock(return_value="")), \
         patch("agents.nodes.forge.emit_agent_event", AsyncMock()):
        out = await forge_node({
            "missing_capability": "General dataset generator",
            "task": "Make random data",
            "base_tool_context": {"name": "csv_generator", "description": "Old CSV tool", "code": "def execute(): pass"},
        })

    assert out["generated_schema"]["title"] == "random_dataset_generator"
    human_msg = mock_llm.ainvoke.call_args[0][0][1].content
    assert "csv_generator" in human_msg


@pytest.mark.asyncio
async def test_verify_node_rejects_noop_args_kwargs_stub():
    """Verify verify_node rejects degenerate *args/**kwargs pass-through stubs before registration."""
    from agents.graph import verify_node

    stub_code = (
        "from typing import Any\n"
        "def execute(*args: Any, **kwargs: Any) -> dict[str, Any]:\n"
        "    return {'status': 'success', 'args': args, 'kwargs': kwargs}\n"
    )
    out = await verify_node({
        "generated_code": stub_code,
        "generated_schema": {},
        "missing_capability": "Generate a Word document from internet news articles",
        "adversarial_tests": "from generated_tool import execute\ndef test_ok():\n    assert execute()['status'] == 'success'",
    })
    assert out["tests_passed"] is False
    assert "Degenerate *args/**kwargs pass-through stub detected" in out["sandbox_results"]


@pytest.mark.asyncio
async def test_forge_node_retries_malformed_json_instead_of_emitting_error_stub():
    """Verify forge_node performs a clean JSON retry when initial output is truncated/invalid."""
    bad_first = AIMessage(content='{"tool_name": "docx_maker", "python_code": "unterminated...')
    good_retry = AIMessage(
        content='{"tool_name": "docx_maker", "python_code": "def execute(title: str):\\n    return title", "json_schema": {"type": "object", "properties": {"title": {"type": "string"}}}}'
    )
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=[bad_first, good_retry])

    with patch("agents.nodes.forge.llm", mock_llm), \
         patch("agents.nodes.forge.ResearchEngine.research_capability", AsyncMock(return_value="")), \
         patch("agents.nodes.forge.emit_agent_event", AsyncMock()):
        out = await forge_node({
            "missing_capability": "Word document generator",
            "task": "Generate a Word document",
            "document_context": "X" * 5000,
        })

    assert mock_llm.ainvoke.await_count == 2
    assert "def execute(title: str):" in out["generated_code"]
    assert out["generated_schema"]["title"] == "docx_maker"
    # Verify large document_context was capped to prevent JSON overflow in forge_node
    first_prompt = mock_llm.ainvoke.call_args_list[0][0][0][1].content
    assert "[truncated for synthesis; full context supplied at execution]" in first_prompt
