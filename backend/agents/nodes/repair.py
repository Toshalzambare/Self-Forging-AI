import ast
import json
import logging
from pydantic import BaseModel, Field
from agents.state import AgentState
from agents.llm import llm, resolve_llm
from agents.utils import extract_json_from_text
from agents.utils.json_parser import extract_code_fallback
from agents.research.engine import ResearchEngine
from langchain_core.messages import SystemMessage, HumanMessage
from observability import emit_agent_event, AgentLifecycleEvent

logger = logging.getLogger(__name__)

async def repair_node(state: AgentState) -> dict:
    """
    The Repair Loop Node.
    Reads the error trace from the Sandbox and rewrites the generated code
    to fix the bugs, augmented with autonomous web research on the error.
    """
    attempts = state.get("repair_attempts", 0)
    errors = state.get("sandbox_results", "")
    code = state.get("generated_code", "")
    user_id = state.get("user_id", "")
    session_id = state.get("session_id", "")

    if user_id:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.REPAIR_ATTEMPT,
            status="in_progress",
            summary=f"Synthesizing repair patch based on sandbox failures (attempt {attempts + 1})...",
            data={
                "attempt": attempts + 1,
                "errors": errors[:500],
                "logs": errors,
                "thought": f"Sandbox tests failed. Inspecting pytest failure trace and synthesizing repair patch (attempt {attempts + 1}/3).",
            },
        )

    repair_guidance = ""
    if errors:
        try:
            repair_guidance = await ResearchEngine.research_error(errors, code)
        except Exception as e:
            logger.warning("Research error failed: %s", str(e))
            repair_guidance = ""

    if user_id and "Verified Error Resolution Guidance" in repair_guidance:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.AGENT_THINKING,
            status="in_progress",
            summary=f"Retrieved web remediation guidance for repair attempt {attempts + 1}.",
            data={
                "attempt": attempts + 1,
                "thought": f"Searched web knowledge bases for fix patterns (attempt {attempts + 1}).",
                "research_context": repair_guidance[:700],
            },
        )

    sys_prompt = SystemMessage(content="""
You are the Repair Engineer. The previously forged Python tool failed its adversarial tests or Admission Gate security check.
Your job is to read the code and the error trace, and output the fully corrected Python code.
Rules:
1. Keep the `execute` function signature compatible with the tool schema.
2. Allowed modules ONLY: math, re, collections, itertools, json, csv, zlib, struct, binascii, gzip, html, xml.sax.saxutils, base64, random, datetime, time, string, decimal, fractions, statistics, hashlib, copy, bisect, heapq, functools, typing, pydantic, urllib.parse, asyncio, dataclasses, enum, uuid, textwrap, and `from io import BytesIO, StringIO`.
3. NEVER import bare `io`, `zipfile`, `os`, `sys`, `subprocess`, `pathlib`, `socket`, `tempfile`, `urllib.request`, or call `open()`, `eval()`, `exec()`. For XLSX/ZIP generation, pack OOXML bytes directly in memory using `zlib`, `struct`, `xml.sax.saxutils`, `base64`, and `BytesIO` (zero disk I/O).

Return ONLY a valid JSON object with newlines escaped as \\n inside standard double quotes (never use triple quotes \"\"\" inside JSON) and EXACTLY this key:
{
  "python_code": "The complete, fixed Python script containing the `execute` function."
}
""")

    cap_goal = state.get("missing_capability", "")
    expected_schema = state.get("generated_schema", {})
    user_content = f"Here is the broken code:\n\n{code}\n\nHere is the error trace from Pytest:\n\n{errors}\n"
    if cap_goal:
        user_content += f"\nRequired Capability Goal (do NOT simplify into a *args/**kwargs stub):\n{cap_goal}\n"
    if expected_schema:
        user_content += f"\nExpected JSON Schema:\n{expected_schema}\n"
    if repair_guidance:
        user_content += f"\n{repair_guidance}\n"
    user_content += "\nPlease fix the code."

    user_prompt = HumanMessage(content=user_content)
    
    active_llm = resolve_llm(llm, state.get("model"))
    response = await active_llm.ainvoke([sys_prompt, user_prompt])
    content = response.content
    
    try:
        data = extract_json_from_text(content)
        repaired_code = data.get("python_code", "")
    except Exception:
        repaired_code = extract_code_fallback(str(content), marker="def execute") or code

    if repaired_code and repaired_code != code:
        try:
            ast.parse(repaired_code)
        except SyntaxError:
            logger.warning("Repaired code attempt %d has syntax error; retaining parsed code.", attempts + 1)

    if user_id and repaired_code:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.FORGE_STARTED,
            status="in_progress",
            summary=f"Updated tool code for repair attempt {attempts + 1}; re-running verification.",
            data={
                "attempt": attempts + 1,
                "code": repaired_code,
                "tests": state.get("adversarial_tests", ""),
                "schema": state.get("generated_schema", {}),
            },
        )

    return {
        "generated_code": repaired_code,
        "repair_attempts": attempts + 1,
        "documentation_context": repair_guidance,
        "messages": [{"role": "assistant", "content": f"I encountered an error and repaired the code. Attempt {attempts + 1}."}]
    }
