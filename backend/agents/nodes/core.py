"""
Core Node:
Analyzes user tasks, determines if forging a tool is required,
and coordinates tool reuse via Hybrid Tool Search and Dual-Gate admission.
"""
import asyncio
import logging
from typing import Dict, Any
from agents.state import AgentState
from langchain_openai import ChatOpenAI
from agents.llm import llm, get_llm
from agents.utils import extract_json_from_text
from agents.nodes.reply_streamer import build_identity_prompt
from agents.nodes.runtime_exec import (
    handle_runtime_execution,
    resolve_active_llm,
    stream_direct_answer,
    stream_words_to_callback,
    try_reuse_registered_tool,
)
from agents.research.query_research import resolve_task_contexts
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from observability import emit_agent_event, AgentLifecycleEvent

logger = logging.getLogger(__name__)


def _extract_user_prompt(messages: list, fallback_task: str) -> str:
    """Extract prompt text from messages (newest first) or fallback to task string."""
    for m in reversed(messages):
        if hasattr(m, "content") and getattr(m, "type", "") in ["human", "user"]:
            return str(m.content)
        if isinstance(m, dict) and m.get("role") in ["human", "user"]:
            return str(m.get("content", ""))
    return fallback_task or ""


async def core_node(state: AgentState) -> dict:
    """
    The Core Agent Node.
    Decides whether to reuse existing tools via Hybrid Search, forge new tools,
    or execute registered tools.
    """
    messages = state.get("messages", [])
    if not messages:
        return {"messages": []}

    # If tool was forged and successfully registered, execute it at runtime
    if state.get("is_registered"):
        return await handle_runtime_execution(state)

    # Forge already attempted and failed or registration rejected: terminate cleanly
    if state.get("generated_code") and (not state.get("tests_passed") or not state.get("is_registered")):
        return {"missing_capability": "", "messages": []}

    task_prompt = _extract_user_prompt(messages, state.get("task", ""))
    user_id = state.get("user_id")
    session_id = state.get("session_id", "")
    model_override = state.get("model")
    if hasattr(llm, "mock_calls") or not isinstance(llm, ChatOpenAI):
        active_llm = llm
    elif model_override:
        active_llm = get_llm(model=model_override)
    else:
        active_llm = llm

    if user_id and task_prompt:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.AGENT_THINKING,
            status="in_progress",
            summary="Analyzing task and evaluating tool registry...",
            data={"task": task_prompt[:120], "model": state.get("model") or "default"},
        )

    base_tool_ctx = None
    doc_ctx = state.get("document_context", "")
    effective_doc_ctx, web_text, web_items = await resolve_task_contexts(
        task_prompt, doc_ctx, user_id=user_id or "", session_id=session_id
    )
    # 1. Novel Hybrid Tool Search: Check if existing tool in registry matches user request
    if task_prompt:
        reused_state, base_tool_ctx = await try_reuse_registered_tool(
            state=state, task_prompt=task_prompt, effective_doc_ctx=effective_doc_ctx, web_items=web_items
        )
        if reused_state is not None:
            return reused_state

    # 2. No matching tool found — evaluate whether to forge a new tool
    sys_prompt = SystemMessage(content=f"""
{build_identity_prompt(model_override)}

Your role as the Core Orchestration Node is to determine whether the user request requires executing/forging a Python computational tool or can be answered directly.

MANDATORY RULES:
1. ANY request involving mathematical computation, number sequences, statistical metrics, data/log parsing, financial formulas, string/text transformation, hashing, sorting, redaction, unit conversions, generating/exporting downloadable files (CSV, JSON, Markdown, TXT, HTML, XLSX, DOCX, PDF, reports), or custom algorithms MUST have "is_tool_needed": true.
2. Describe `missing_capability_description` as a GENERAL-PURPOSE, REUSABLE parameterized capability (NOT tied to one prompt's specific sample column names or fixed numbers — e.g. "General-purpose parameterized random tabular dataset generator supporting custom columns, row count, and CSV/XLSX/JSON export", NOT "Generate random names, fees, mobile numbers").
3. NEVER calculate mathematics, algorithms, or aggregates in your head. Always delegate to a synthesized Python tool to guarantee exact accuracy.
4. Set "is_tool_needed": false ONLY for conversational greetings, identity/capability questions ("who are you"), conceptual explanations, or direct Q&A answered directly from `Live Internet Search Results` / uploaded documents without needing code execution or file export. When answering directly, respond accurately as Self-Forging AI (never claim to be Gemini/GPT/Claude as your identity), and ONLY cite `[[doc:<filename>]]` if the user's question relies on an attached file.

Return ONLY a valid JSON object with EXACTLY this structure:
{{
  "is_tool_needed": true,
  "missing_capability_description": "Clear description of the required Python function",
  "response_to_user": "Synthesizing a dedicated tool..."
}}
""")

    task_input = f"User Request: {task_prompt}"
    if effective_doc_ctx:
        task_input += f"\n\nContext from documents / live web search:\n{effective_doc_ctx}"

    response = await active_llm.ainvoke([sys_prompt, HumanMessage(content=task_input)])
    content = str(response.content)

    try:
        data = extract_json_from_text(content)
        is_tool_needed = bool(data.get("is_tool_needed", False))
        missing_cap = data.get("missing_capability_description", "")
        reply = data.get("response_to_user", "Processing request...")
    except Exception as e:
        logger.warning("JSON parsing failed in core_node: %s. Analyzing task keywords for fallback.", e)
        comp_keywords = [
            "calculate", "compute", "fibonacci", "algorithm", "prime", "factorial",
            "convert", "hash", "parse", "sort", "tool", "sequence", "solve", "math",
            "analyze", "extract", "statistics", "redact", "sanitize",
        ]
        task_lower = task_prompt.lower()
        if any(kw in task_lower for kw in comp_keywords):
            is_tool_needed = True
            missing_cap = task_prompt
            reply = f"Synthesizing a specialized Python tool to fulfill your request: {task_prompt}"
        else:
            is_tool_needed = False
            missing_cap = ""
            reply = content.strip() if content.strip() else "I have processed your request."

    detail_tier = state.get("response_detail_level") or "mid"
    max_tok = state.get("response_max_tokens")
    if not is_tool_needed:
        is_trivial_greeting = len(task_prompt.split()) <= 3 and not effective_doc_ctx
        if (
            not is_trivial_greeting
            and (effective_doc_ctx or detail_tier in ("mid", "high"))
            and not hasattr(active_llm, "mock_calls")
            and isinstance(active_llm, ChatOpenAI)
        ):
            direct_llm = resolve_active_llm(model_override, max_tokens=max_tok)
            reply = await stream_direct_answer(
                active_llm=direct_llm,
                task=task_prompt,
                context_text=effective_doc_ctx,
                attachments=state.get("attachments") or [],
                detail_level=detail_tier,
                max_tokens=max_tok,
                token_cb=state.get("token_callback"),
                model_name=model_override,
            )
        else:
            await stream_words_to_callback(reply, state.get("token_callback"))

    out = {
        "missing_capability": missing_cap if is_tool_needed else "",
        "base_tool_context": base_tool_ctx if is_tool_needed else None,
        "messages": [AIMessage(content=reply)],
    }
    if is_tool_needed and web_items:
        out["document_context"] = effective_doc_ctx
        out["web_results"] = web_items
    return out
