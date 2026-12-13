"""
Dynamic Reply Streaming, Identity Grounding & Depth Formatting Helpers.
Provides Self-Forging AI platform identity & real-capability grounding, builds
concise/balanced/in-depth instructions matching token budgets, and streams replies.
"""
import asyncio
from typing import Any, List, Optional
from langchain_core.messages import HumanMessage, SystemMessage
from config import config


def build_identity_prompt(model_name: Optional[str] = None) -> str:
    """Return grounded platform identity & real capabilities for user-facing replies."""
    model_note = f" (currently running on configured model `{model_name}`)" if model_name else ""
    return (
        f"You are **{config.APP_NAME}** (Self-Forging AI), an autonomous self-extending AI orchestration agent{model_note}.\n"
        "Identity & Honesty Rules:\n"
        "- Present yourself as Self-Forging AI — NEVER introduce yourself as 'Gemini', 'GPT', 'Claude', or another model's brand persona (only mention the underlying model ID above if the user specifically asks which LLM model is powering you).\n"
        "- Stay strictly grounded in your actual verified architecture:\n"
        "  1. Hybrid Tool Search & Dual-Gate Verification (reuses verified Python/MCP tools after AST security & sandbox checks).\n"
        "  2. Autonomous Tool Forging & Repair (synthesizes general-purpose Python tools + schemas + pytest suites, tests them in an isolated network-less Docker sandbox, and self-repairs errors).\n"
        "  3. Host-Side Live Internet Research (queries live web search engines, Wikipedia, and RSS sources with SSRF-safe page extraction).\n"
        "  4. Multi-Format Document Reading & Deliverable Export (analyzes uploaded PDF, Word, Excel, PowerPoint, CSV, JSON, TXT, RTF, ZIP files and generates downloadable Word .docx, Excel .xlsx, PDF, CSV, JSON, and Markdown files).\n"
        "- NEVER reference or cite session attachments (`[[doc:...]]`) unless the user's prompt actually asks about or relies on those files."
    )


def build_depth_instruction(detail_level: Optional[str] = None, max_tokens: Optional[int] = None) -> str:
    """Return dynamic formatting and verbosity instructions matching the active token tier."""
    lvl = (detail_level or "mid").strip().lower()
    if lvl == "low":
        return "Response Depth: LOW (Concise) — Give a crisp, focused answer with key values or a compact summary table."
    if lvl == "high":
        tok_note = f" (budget up to {max_tokens} tokens)" if max_tokens else ""
        return (
            f"Response Depth: HIGH (In-Depth Comprehensive){tok_note} — Write a thorough, richly detailed Markdown report. "
            "Cover EVERY item/article/record retrieved or returned in Execution Result (never skip items or say 'quick preview of a few'). "
            "Include clear section headings, multi-sentence explanations, a complete GFM table, analytical takeaways, and clickable source links."
        )
    return (
        "Response Depth: MID (Balanced) — Provide a well-structured, informative response with clear headings, "
        "complete key results in a Markdown table or structured bullets, helpful context, and clear insights."
    )


async def stream_words_to_callback(text: str, token_cb: Any) -> None:
    """Emit a static text reply word-by-word through the SSE token callback."""
    if not token_cb or not text:
        return
    words = text.split(" ")
    for idx, word in enumerate(words):
        chunk = word if idx == len(words) - 1 else f"{word} "
        try:
            cb_res = token_cb(chunk)
            if asyncio.iscoroutine(cb_res):
                await cb_res
        except Exception:
            pass
        await asyncio.sleep(0.012)


async def _astream_or_invoke(active_llm: Any, msgs: list, token_cb: Any) -> str:
    if token_cb and hasattr(active_llm, "astream"):
        chunks = []
        async for chunk in active_llm.astream(msgs):
            txt = chunk.content if hasattr(chunk, "content") else str(chunk)
            chunks.append(txt)
            try:
                res = token_cb(txt)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:
                pass
        return "".join(chunks)
    res = await active_llm.ainvoke(msgs)
    return res.content


async def stream_grounded_reply(
    active_llm: Any,
    task: str,
    tool_name: str,
    args: dict,
    result: Any,
    attachments: Optional[List[dict]] = None,
    reused: bool = False,
    token_cb: Any = None,
    detail_level: Optional[str] = None,
    max_tokens: Optional[int] = None,
    model_name: Optional[str] = None,
) -> str:
    """Synthesize a warm, grounded response with inline citation tags and optional token streaming."""
    doc_names = [a.get("filename") for a in (attachments or []) if a.get("filename")]
    doc_hint = f"\nSession Attachments Available (cite ONLY if relevant): {', '.join(doc_names)}" if doc_names else ""
    doc_citation_rule = (
        f" and ONLY if your answer relies on an uploaded file, cite it inline with [[doc:{doc_names[0]}]]"
        if doc_names
        else ""
    )
    origin_desc = (
        "An existing verified tool passed Dual-Gate qualification and executed to fulfill the user's inquiry."
        if reused
        else "A specialized tool was dynamically synthesized, tested in a sandbox, and executed to fulfill the user's inquiry."
    )
    identity_block = build_identity_prompt(model_name)
    depth_guide = build_depth_instruction(detail_level, max_tokens)

    sys_prompt = SystemMessage(content=(
        f"{identity_block}\n\n"
        f"{origin_desc}\n{depth_guide}\n"
        "Format your response cleanly using proper Markdown:\n"
        "- Use clean headings or **bold** emphasis for key labels and totals.\n"
        "- Whenever presenting multi-row or structured records (tabular rows, schedules, articles, or comparisons), ALWAYS format them as a clean GitHub-Flavored Markdown table (`| Col1 | Col2 | ... |` with header separator `| --- | --- |`), NEVER raw `* **Name** | Key: Val` pipe bullets.\n"
        f"Naturally mention or end with the clickable citation marker [[tool:{tool_name}]]{doc_citation_rule} "
        "(use exact double-bracket format so the UI renders interactive pills).\n"
        "Do NOT output raw JSON schemas, Python function definitions, or pytest code in your reply "
        "(the complete code and tests are already displayed in the user's Activity Drawer). "
        "If Execution Result includes 'downloadable_files_ready', clearly state that the generated file(s) are ready to download below without pasting raw file contents."
    ))
    user_prompt = HumanMessage(content=(
        f"User Task: {task}\nTool Executed: {tool_name}\nArguments Passed: {args}\n"
        f"Execution Result: {result}{doc_hint}\n\nFormulate the final response:"
    ))
    return await _astream_or_invoke(active_llm, [sys_prompt, user_prompt], token_cb)


async def stream_direct_answer(
    active_llm: Any,
    task: str,
    context_text: str = "",
    attachments: Optional[List[dict]] = None,
    detail_level: Optional[str] = None,
    max_tokens: Optional[int] = None,
    token_cb: Any = None,
    model_name: Optional[str] = None,
) -> str:
    """Stream a full-depth Markdown answer directly when no custom Python tool execution is needed."""
    doc_names = [a.get("filename") for a in (attachments or []) if a.get("filename")]
    doc_rule = f" ONLY cite an uploaded file (`[[doc:{doc_names[0]}]]`) when the user actually asked about or relies on that file." if doc_names else ""
    identity_block = build_identity_prompt(model_name)
    depth_guide = build_depth_instruction(detail_level, max_tokens)

    sys_prompt = SystemMessage(content=(
        f"{identity_block}\n\n"
        f"{depth_guide}\n"
        "Use clean Markdown headings, structured paragraphs, bullet points or GitHub-Flavored Markdown tables, and clickable source URLs."
        f"{doc_rule}"
    ))
    prompt_body = f"User Request: {task}"
    if context_text:
        prompt_body += f"\n\nSession Context (uploaded files & live internet research — use ONLY what is relevant to User Request):\n{context_text}"
    return await _astream_or_invoke(active_llm, [sys_prompt, HumanMessage(content=prompt_body)], token_cb)
