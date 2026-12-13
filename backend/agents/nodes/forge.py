import ast
import json
import logging
from pydantic import BaseModel, Field
from agents.state import AgentState
from agents.llm import llm, resolve_llm
from agents.utils import extract_json_from_text
from agents.utils.json_parser import extract_code_fallback
from agents.research.engine import ResearchEngine
from sandbox.profiler import check_security
from langchain_core.messages import SystemMessage, HumanMessage
from observability import emit_agent_event, AgentLifecycleEvent

logger = logging.getLogger(__name__)

async def forge_node(state: AgentState) -> dict:
    """
    The Tool Forge Node.
    Takes a `missing_capability` description and generates robust Python code 
    along with a JSON schema defining its parameters.
    """
    capability = state.get("missing_capability", "")
    if not capability:
        return {}

    user_id = state.get("user_id", "")
    session_id = state.get("session_id", "")
    if user_id:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.FORGE_STARTED,
            status="in_progress",
            summary=f"Synthesizing new tool for capability: {capability[:100]}...",
            data={
                "capability": capability,
                "thought": f"Designing standalone Python implementation and JSON parameter schema for: {capability[:140]}",
            },
        )

    doc_context = state.get("documentation_context")
    if not doc_context:
        try:
            doc_context = await ResearchEngine.research_capability(capability)
        except Exception as e:
            logger.warning("Research capability failed: %s", str(e))
            doc_context = ""

    if user_id and doc_context:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.AGENT_THINKING,
            status="in_progress",
            summary="Retrieved external technical documentation to ground implementation.",
            data={
                "thought": "Consulted web documentation snippets to ensure accurate formulas, APIs, and edge-case handling.",
                "research_context": doc_context[:800],
            },
        )

    sys_prompt = SystemMessage(content="""
You are the Tool Forge. Write a standalone, robust Python script implementing the requested capability, its JSON parameter schema, unit tests, and extracted call arguments in one response.
Rules:
1. `python_code`: MUST contain `execute(...)`. Prefer stdlib modules (math, re, collections, itertools, json, datetime, statistics, decimal). Pure computation only (no network, file writes, os/sys/subprocess/eval/exec). Guard against ZeroDivisionError, OverflowError, and invalid numeric inputs safely.
2. `json_schema`: valid JSON Schema dictionary for `execute(...)` arguments.
3. `pytest_code`: 4-5 valid pytest functions (`from generated_tool import execute\\nimport pytest\\n...`) verifying realistic scenarios and safe boundary handling (never assert mathematically wrong results; import only pytest, generated_tool, math, json, re, statistics, decimal).
4. `tool_arguments`: JSON object matching `json_schema` extracted from the user request (use {} if no runtime args are needed).

Return ONLY a valid JSON object with newlines escaped as \\n inside double quotes (never use triple quotes \"\"\" inside JSON) with keys:
{
  "python_code": "...",
  "json_schema": { ... },
  "pytest_code": "...",
  "tool_arguments": { ... }
}
""")

    original_task = state.get("task", "")
    user_content = f"Please forge a tool for the following capability:\n{capability}"
    if original_task and original_task.strip() != capability.strip():
        user_content += f"\n\nOriginal User Request (MUST satisfy every formula, rule, field, and classification verbatim):\n{original_task}"
    if doc_context:
        user_content += f"\n\n{doc_context}"
    user_doc_context = state.get("document_context")
    if user_doc_context:
        user_content += f"\n\nAttached user document context:\n{user_doc_context}"

    user_prompt = HumanMessage(content=user_content)

    active_llm = resolve_llm(llm, state.get("model"))
    response = await active_llm.ainvoke([sys_prompt, user_prompt])
    content = response.content

    pytest_code = ""
    tool_args = {}
    try:
        data = extract_json_from_text(content)
        python_code = data.get("python_code", "")
        json_schema = data.get("json_schema", {})
        raw_tests = data.get("pytest_code", "") or ""
        raw_args = data.get("tool_arguments", {})
        if isinstance(raw_args, dict):
            tool_args = raw_args
        if isinstance(raw_tests, str) and "def test_" in raw_tests:
            try:
                ast.parse(raw_tests)
                if not check_security(raw_tests):
                    pytest_code = raw_tests
            except Exception:
                pytest_code = ""
    except Exception:
        python_code = extract_code_fallback(str(content), marker="def execute") or "# Error generating code: invalid JSON output"
        json_schema = {}

    if user_id and python_code:
        tool_label = (json_schema.get("title") or json_schema.get("name") or "forged_tool") if isinstance(json_schema, dict) else "forged_tool"
        next_step = "Running synthesized pytest suite in sandbox." if pytest_code else "Handing off to adversarial test generator."
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.FORGE_STARTED,
            status="in_progress",
            summary=f"Drafted Python module '{tool_label}' ({len(python_code.splitlines())} lines).",
            data={
                "tool_name": tool_label,
                "code": python_code,
                "tests": pytest_code,
                "schema": json_schema,
                "thought": f"Generated Python implementation '{tool_label}' ({len(python_code.splitlines())} lines). {next_step}",
            },
        )

    out = {
        "generated_code": python_code,
        "generated_schema": json_schema,
        "repair_attempts": 0,  # Reset attempts for new tool
        "documentation_context": doc_context,
    }
    if pytest_code:
        out["adversarial_tests"] = pytest_code
    if tool_args:
        out["tool_arguments"] = tool_args
    return out
