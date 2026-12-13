import ast
import json
import logging
from pydantic import BaseModel, Field
from agents.state import AgentState
from agents.llm import llm, resolve_llm
from agents.utils import extract_json_from_text
from agents.utils.json_parser import extract_code_fallback
from agents.research.engine import ResearchEngine
from agents.research.query_research import hydrate_web_articles_in_args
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
You are the Tool Forge. Write a standalone, GENERAL-PURPOSE, parameterized Python module implementing the capability, its JSON parameter schema, unit tests, and extracted call arguments in one response.
Rules:
1. `tool_name`: clean semantic snake_case name describing the general reusable capability (e.g. `random_dataset_generator`, `loan_underwriting_engine`), NOT hardcoded to specific prompt entities.
2. `python_code`: MUST contain a general-purpose, parameterized `execute(...)` function where specific columns, filenames, counts, formulas, thresholds, or formats come from arguments with sensible defaults — NEVER hardcode one prompt's sample rows, exact field list, or fixed file values when they can be parameters.
3. Allowed stdlib modules include math, re, collections, itertools, json, datetime, statistics, decimal, random, csv, zlib, struct, binascii, base64, gzip, html, xml.sax.saxutils, textwrap, hashlib, uuid, and `from io import BytesIO, StringIO`. Pure in-memory computation ONLY (no `import io`, `os`, `sys`, `open()`, `zipfile`, disk I/O, or network). For generated downloadable files, return `"generated_files": [{"filename": ..., "content": ...}]` for text formats (.csv, .json, .md, .txt, .html) OR `"content_base64"` (base64.b64encode(raw_bytes).decode("ascii")) for binary formats (.xlsx/.docx using zlib+struct+binascii+xml.sax.saxutils+BytesIO, .pdf, .zip). Guard against ZeroDivisionError, OverflowError, and invalid inputs.
4. `json_schema`: valid JSON Schema dictionary for `execute(...)` arguments (with `"title"` matching `tool_name` and `"description"` describing the general capability).
5. `pytest_code`: 4-5 valid pytest functions (`from generated_tool import execute\\nimport pytest\\n...`) verifying realistic general usage and safe edge cases (no triple quotes).
6. `tool_arguments`: concise JSON object matching `json_schema` (e.g. `query`, `top_n`, `filename`, thresholds, column names). Do NOT paste large pre-fetched article lists inside `tool_arguments` — leave `articles` omitted or `null` when live search results exist, as the runtime automatically hydrates all fetched `articles`.
7. NEVER fabricate dummy placeholder records ("In-Memory News Feed", `example.com`, "News Update #1") as runtime fallbacks — require callers to pass `articles`/`items` (raise `ValueError` if empty/missing). For `.docx` exports, generate valid Word OOXML (`[Content_Types].xml`, `_rels/.rels`, `word/document.xml`, and clean `word/styles.xml`) with proper headings, bold titles, metadata, wrapped summaries, and links.

Return ONLY a valid JSON object with newlines escaped as \\n inside double quotes (never use triple quotes \"\"\" inside JSON) with keys:
{
  "tool_name": "...",
  "python_code": "...",
  "json_schema": { ... },
  "pytest_code": "...",
  "tool_arguments": { ... }
}
""")

    original_task = state.get("task", "")
    user_content = f"Please forge a general-purpose reusable tool for the following capability:\n{capability}"
    base_ctx = state.get("base_tool_context")
    if isinstance(base_ctx, dict) and base_ctx.get("code"):
        user_content += (
            f"\n\nExisting Related Base Tool '{base_ctx.get('name', '')}' (evolve/adapt its design cleanly "
            f"instead of starting from scratch if helpful):\nDescription: {base_ctx.get('description', '')}\n"
            f"Base Code:\n{str(base_ctx.get('code', ''))[:2500]}"
        )
    if original_task and original_task.strip() != capability.strip():
        user_content += f"\n\nOriginal User Request (map specific columns/rules/values cleanly into `tool_arguments`!):\n{original_task}"
    if doc_context:
        user_content += f"\n\n{doc_context}"
    user_doc_context = state.get("document_context")
    if user_doc_context:
        trimmed_doc = user_doc_context[:2200] + ("\n... [truncated for synthesis; full context supplied at execution]" if len(user_doc_context) > 2200 else "")
        user_content += f"\n\nDocument / Web Context Preview:\n{trimmed_doc}"

    user_prompt = HumanMessage(content=user_content)

    active_llm = resolve_llm(llm, state.get("model"))
    response = await active_llm.ainvoke([sys_prompt, user_prompt])
    content = response.content

    pytest_code = ""
    tool_args = {}
    parsed_tool_name = ""
    try:
        data = extract_json_from_text(content)
    except Exception:
        fallback_code = extract_code_fallback(str(content), marker="def execute")
        if fallback_code:
            data = {"python_code": fallback_code, "json_schema": {}}
        else:
            retry_prompt = HumanMessage(
                content=(
                    f"Output ONLY valid escaped JSON with keys tool_name, python_code (must define execute), and json_schema "
                    f"for capability: {capability}"
                )
            )
            retry_resp = await active_llm.ainvoke([sys_prompt, retry_prompt])
            try:
                data = extract_json_from_text(retry_resp.content)
            except Exception:
                data = {
                    "python_code": extract_code_fallback(str(retry_resp.content), marker="def execute")
                    or "# Error generating code: invalid JSON output",
                    "json_schema": {},
                }

    python_code = data.get("python_code", "") or "# Error generating code: invalid JSON output"
    json_schema = data.get("json_schema", {}) if isinstance(data.get("json_schema"), dict) else {}
    parsed_tool_name = str(data.get("tool_name") or "").strip()
    if parsed_tool_name and not json_schema.get("title"):
        json_schema["title"] = parsed_tool_name
    raw_tests = data.get("pytest_code", "") or ""
    raw_args = data.get("tool_arguments", {})
    if isinstance(raw_args, dict):
        tool_args = hydrate_web_articles_in_args(raw_args, json_schema, state.get("web_results") or [])
    if isinstance(raw_tests, str) and "def test_" in raw_tests:
        try:
            ast.parse(raw_tests)
            if not check_security(raw_tests):
                pytest_code = raw_tests
        except Exception:
            pytest_code = ""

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
