"""
Failure Explainer Helper:
Synthesizes and streams a clear, user-facing explanation when tool forging
cannot pass Admission Gate or sandbox verification after exhausting retries.
"""
import asyncio
import logging
from typing import Any, Callable, Dict, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from agents.llm import llm, resolve_llm
from agents.state import AgentState

logger = logging.getLogger(__name__)


def _fallback_failure_message(state: AgentState, error_excerpt: str) -> str:
    """Deterministic explanation when LLM streaming is unavailable or unnecessary."""
    attempts = state.get("repair_attempts", 0)
    if state.get("test_suite_missing"):
        reason = "Test generation did not produce a runnable pytest suite (`def test_*`)."
    elif state.get("test_security_rejected"):
        reason = "The generated test suite failed Admission Gate security or syntax checks."
    elif state.get("sandbox_error"):
        reason = "Tool verification could not run because the Docker sandbox is unavailable."
    else:
        reason = f"Verification failed after {attempts} automated repair attempts."

    if error_excerpt:
        return (
            f"I could not complete verification for this tool. **Reason:** {reason}\n\n"
            f"**Last diagnostic trace:**\n```\n{error_excerpt}\n```\n\n"
            "You can simplify the prompt requirements or clarify exact edge-case behavior and try again."
        )
    return reason


async def _emit_stream_words(text: str, token_cb: Optional[Callable[[str], Any]]) -> None:
    """Stream fallback text word-by-word via SSE token callback."""
    if not token_cb or not text:
        return
    words = text.split(" ")
    for idx, word in enumerate(words):
        chunk = word if idx == len(words) - 1 else f"{word} "
        try:
            res = token_cb(chunk)
            if asyncio.iscoroutine(res):
                await res
        except Exception:
            pass
        await asyncio.sleep(0.01)


async def explain_forge_failure(state: AgentState) -> Dict[str, Any]:
    """Generate and stream a clear plain-English explanation of why forging failed."""
    attempts = state.get("repair_attempts", 0)
    raw_trace = (state.get("sandbox_results") or "").strip()
    error_excerpt = raw_trace[-1200:] if len(raw_trace) > 1200 else raw_trace
    token_cb = state.get("token_callback")

    if state.get("sandbox_error"):
        explanation = _fallback_failure_message(state, error_excerpt)
        await _emit_stream_words(explanation, token_cb)
        return {
            "messages": [AIMessage(content=explanation, additional_kwargs={
                "forge_data": {"is_tool_forged": False, "failed": True, "repair_attempts": attempts, "last_error": error_excerpt}
            })]
        }

    task = state.get("task", "")
    failure_kind = (
        "Security/syntax rejection by Admission Gate" if state.get("test_security_rejected")
        else "Missing runnable pytest cases" if state.get("test_suite_missing")
        else f"Pytest failure unresolved after {attempts} repair attempts"
    )
    sys_msg = SystemMessage(content=(
        "You are a helpful AI assistant explaining to the end user why automated tool creation failed. "
        "Be clear, honest, and concise in plain Markdown (2-4 short sentences + optional bullet points). "
        "Explain the exact blocking error from the verification trace, mention how many attempts ran, "
        "and suggest how the user can clarify or adjust the request. Do not dump huge code blocks."
    ))
    human_msg = HumanMessage(content=(
        f"User Request: {task[:500]}\n"
        f"Failure Category: {failure_kind}\n"
        f"Repair Attempts Completed: {attempts}\n"
        f"Verification Trace:\n{error_excerpt or 'No trace captured.'}"
    ))

    explanation = ""
    try:
        active_llm = resolve_llm(llm, state.get("model"))
        if hasattr(active_llm, "astream") and not hasattr(active_llm, "mock_calls"):
            chunks = []
            async for piece in active_llm.astream([sys_msg, human_msg]):
                text = getattr(piece, "content", "") or ""
                if text:
                    chunks.append(text)
                    if token_cb:
                        res = token_cb(text)
                        if asyncio.iscoroutine(res):
                            await res
            explanation = "".join(chunks).strip()
        else:
            res = await active_llm.ainvoke([sys_msg, human_msg])
            explanation = str(getattr(res, "content", "") or "").strip()
            await _emit_stream_words(explanation, token_cb)
    except Exception as exc:
        logger.warning("Failure explainer LLM failed (%s); using deterministic explanation.", exc)
        explanation = ""

    if not explanation:
        explanation = _fallback_failure_message(state, error_excerpt)
        await _emit_stream_words(explanation, token_cb)

    return {
        "messages": [
            AIMessage(
                content=explanation,
                additional_kwargs={
                    "forge_data": {
                        "is_tool_forged": False,
                        "failed": True,
                        "repair_attempts": attempts,
                        "last_error": error_excerpt,
                    }
                },
            )
        ]
    }
