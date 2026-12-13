import ast
import json
import re
from pydantic import BaseModel, Field
from agents.state import AgentState
from agents.llm import llm, resolve_llm
from agents.utils import extract_json_from_text
from agents.utils.json_parser import extract_code_fallback
from sandbox.profiler import check_security
from langchain_core.messages import SystemMessage, HumanMessage
from observability import emit_agent_event, AgentLifecycleEvent


def _sanitize_test_syntax(code_str: str) -> str:
    """Validate pytest syntax with ast.parse; strip broken docstrings if invalid."""
    if not code_str or not code_str.strip():
        return code_str
    try:
        ast.parse(code_str)
        return code_str
    except SyntaxError:
        cleaned = re.sub(r'"""[\s\S]*?"""', "", code_str)
        cleaned = re.sub(r"'''[\s\S]*?'''", "", cleaned).strip()
        try:
            ast.parse(cleaned)
            return cleaned
        except SyntaxError:
            return code_str

async def tester_node(state: AgentState) -> dict:
    """
    The Adversarial Tester Node (Patent Focus).
    Generates an isolated Pytest file containing 3-5 edge case tests designed
    to break the generated code.
    """
    code = state.get("generated_code", "")
    if not code:
        return {}

    user_id = state.get("user_id", "")
    session_id = state.get("session_id", "")
    schema = state.get("generated_schema", {})
    tool_label = (schema.get("title") or schema.get("name") or "") if isinstance(schema, dict) else ""

    existing_tests = state.get("adversarial_tests", "")
    if (
        existing_tests
        and "def test_" in existing_tests
        and not state.get("test_security_rejected")
        and not state.get("test_suite_missing")
    ):
        try:
            ast.parse(existing_tests)
            if not check_security(existing_tests):
                test_count = existing_tests.count("def test_")
                if user_id:
                    await emit_agent_event(
                        user_id=user_id,
                        session_id=session_id,
                        event=AgentLifecycleEvent.SANDBOX_TESTING,
                        status="in_progress",
                        summary=f"Using forged unit test suite ({test_count} test cases); preparing Docker sandbox verification.",
                        data={
                            "code": code,
                            "tests": existing_tests,
                            "schema": schema,
                            "tool_name": tool_label,
                            "skipped_llm": True,
                        },
                    )
                return {
                    "adversarial_tests": existing_tests,
                    "test_repair_attempts": state.get("test_repair_attempts", 0),
                    "test_security_rejected": False,
                    "test_suite_missing": False,
                }
        except SyntaxError:
            pass

    if user_id:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.SANDBOX_TESTING,
            status="in_progress",
            summary="Generating adversarial edge-case unit test suite...",
            data={
                "has_code": True,
                "code": code,
                "schema": schema,
                "tool_name": tool_label,
                "thought": "Writing 3–5 adversarial pytest cases (boundary values, invalid inputs, type checks) to stress-test the code.",
            },
        )
    
    test_attempts = state.get("test_repair_attempts", 0)
    if state.get("test_security_rejected") or state.get("test_suite_missing"):
        test_attempts += 1

    sys_prompt = SystemMessage(content="""
You are the Adversarial Tester. Your job is to read the provided Python code and generate a suite of 3-5 Pytest tests.
Rules:
1. Test realistic cases plus valid edge/boundary cases (e.g. empty lists, zero values, extreme numbers). Never assert mathematically wrong outcomes (e.g. check signs carefully: negative/negative is positive!). When testing error-handling behavior on invalid input without explicit exception specification, allow `(ValueError, ZeroDivisionError, TypeError)` or assert the returned schema rather than forcing one rigid exception class.
2. Output valid Python containing standard `pytest` functions (e.g. `def test_xyz():`).
3. Assume the code you are testing is in a module called `generated_tool` and import its `execute` function: `from generated_tool import execute`.
4. Import ONLY `pytest`, `generated_tool`, and safe computational modules (math, re, json, csv, zlib, struct, binascii, base64, collections, itertools, datetime, decimal, statistics, or `from io import BytesIO, StringIO`). NEVER import bare `io`, os, sys, signal, threading, subprocess, socket, unittest, or any file/network I/O module.
5. Format output as valid JSON with newlines escaped as \\n inside a single double-quoted string. NEVER use triple quotes (\"\"\") inside JSON.

Return ONLY a valid JSON object with EXACTLY this key:
{
  "pytest_code": "from generated_tool import execute\\nimport pytest\\n..."
}
""")

    user_content = f"Here is the generated code:\n\n{code}\n\nGenerate the Pytest file to ruthlessly test it."
    if state.get("test_security_rejected"):
        reason = state.get("sandbox_results") or "banned/unsafe modules or syntax error"
        user_content += (
            f"\n\nCRITICAL: Your previous test suite was REJECTED ({reason}). "
            "Import ONLY pytest and pure computational modules, and return valid escaped JSON without triple quotes."
        )
    elif state.get("test_suite_missing"):
        user_content += "\n\nCRITICAL: Your previous test suite did not contain any runnable pytest test functions (e.g. 'def test_*'). Ensure your response contains valid, runnable pytest test functions."
    user_prompt = HumanMessage(content=user_content)
    
    active_llm = resolve_llm(llm, state.get("model"))
    response = await active_llm.ainvoke([sys_prompt, user_prompt])
    content = response.content
    
    try:
        data = extract_json_from_text(content)
        pytest_code = data.get("pytest_code", "")
    except Exception:
        pytest_code = extract_code_fallback(str(content), marker="def test_") or "# Error generating tests: invalid JSON output"

    pytest_code = _sanitize_test_syntax(pytest_code)

    if user_id and pytest_code:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.SANDBOX_TESTING,
            status="in_progress",
            summary="Adversarial pytest suite ready; preparing Docker sandbox verification.",
            data={
                "code": code,
                "tests": pytest_code,
                "schema": schema,
                "tool_name": tool_label,
            },
        )

    return {
        "adversarial_tests": pytest_code,
        "test_repair_attempts": test_attempts,
        "test_security_rejected": False,
        "test_suite_missing": False,
    }

