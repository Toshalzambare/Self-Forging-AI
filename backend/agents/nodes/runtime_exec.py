"""
Runtime Tool Execution Helper.
Executes forged and verified tools and synthesizes grounded agent responses.
"""
import asyncio
import logging
import sys
from typing import Dict, Any, List, Optional
from agents.state import AgentState
from langchain_openai import ChatOpenAI
from agents.llm import llm, get_llm
from agents.execution.tool_runner import execute_tool, extract_tool_arguments
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from observability import emit_agent_event, AgentLifecycleEvent

logger = logging.getLogger(__name__)


def resolve_active_llm(model_override: Optional[str]):
    """Resolve the active LLM while preserving unit-test mock patches on core/runtime_exec."""
    core_mod = sys.modules.get("agents.nodes.core")
    if core_mod and hasattr(core_mod, "llm") and (hasattr(core_mod.llm, "mock_calls") or not isinstance(core_mod.llm, ChatOpenAI)):
        return core_mod.llm
    if hasattr(llm, "mock_calls") or not isinstance(llm, ChatOpenAI):
        return llm
    if model_override:
        return get_llm(model=model_override)
    return llm


async def stream_grounded_reply(
    active_llm: Any,
    task: str,
    tool_name: str,
    args: dict,
    result: Any,
    attachments: Optional[List[dict]] = None,
    reused: bool = False,
    token_cb: Any = None,
) -> str:
    """Synthesize a warm, human-friendly response with inline citation tags and optional token streaming."""
    doc_names = [a.get("filename") for a in (attachments or []) if a.get("filename")]
    doc_hint = f"\nAttached Documents Referenced: {', '.join(doc_names)}" if doc_names else ""
    doc_citation_rule = (
        f" and if your answer relies on any uploaded file, cite it inline with [[doc:{doc_names[0]}]]"
        if doc_names
        else ""
    )
    origin_desc = (
        "An existing verified tool passed Dual-Gate qualification and executed to fulfill the user's inquiry."
        if reused
        else "A specialized tool was dynamically synthesized, tested in a sandbox, and executed to fulfill the user's inquiry."
    )

    sys_prompt = SystemMessage(content=(
        "You are an articulate, warm, and helpful AI assistant. "
        f"{origin_desc}\n"
        "Deliver a direct, natural, and engaging response answering the user's question clearly with the computed result.\n"
        f"Naturally mention or end with the clickable citation marker [[tool:{tool_name}]]{doc_citation_rule} "
        "(use exact double-bracket format so the UI renders interactive pills).\n"
        "Do NOT output raw JSON schemas, Python function definitions, or pytest code in your reply "
        "(the complete code and tests are already displayed in the user's Activity Drawer)."
    ))
    user_prompt = HumanMessage(content=(
        f"User Task: {task}\n"
        f"Tool Executed: {tool_name}\n"
        f"Arguments Passed: {args}\n"
        f"Execution Result: {result}{doc_hint}\n\n"
        "Formulate the final response:"
    ))

    if token_cb and hasattr(active_llm, "astream"):
        chunks = []
        async for chunk in active_llm.astream([sys_prompt, user_prompt]):
            txt = chunk.content if hasattr(chunk, "content") else str(chunk)
            chunks.append(txt)
            try:
                res = token_cb(txt)
                if asyncio.iscoroutine(res):
                    await res
            except Exception:
                pass
        return "".join(chunks)

    res = await active_llm.ainvoke([sys_prompt, user_prompt])
    return res.content


async def handle_runtime_execution(state: AgentState) -> Dict[str, Any]:
    """Execute forged and registered tool to formulate final grounded response."""
    tool_id = state.get("registered_tool_id") or "forged_tool"
    tool_name = state.get("registered_tool_name") or tool_id
    user_id = state.get("user_id")
    schema = state.get("generated_schema", {})
    task = state.get("task", "")
    attachments = state.get("attachments") or []
    doc_ctx = state.get("document_context", "")
    task_with_docs = f"{task}\n\nDocument Context:\n{doc_ctx}" if doc_ctx else task

    # 1. Reuse pre-extracted arguments from forge_node when available, else extract via LLM
    pre_args = state.get("tool_arguments")
    if isinstance(pre_args, dict) and pre_args:
        args = pre_args
    elif isinstance(schema, dict) and schema.get("type") == "object" and schema.get("properties") == {}:
        args = {}
    else:
        args = await extract_tool_arguments(
            user_task=task_with_docs,
            tool_name=tool_id,
            schema=schema,
            model=state.get("model"),
        )
    logger.info("Executing runtime tool '%s' with args: %s", tool_id, args)

    # 2. Invoke tool callable
    exec_result = await execute_tool(user_id=user_id, tool_id_or_name=tool_id, arguments=args)

    # 3. Synthesize grounded final response using active model
    active_llm = resolve_active_llm(state.get("model"))
    if exec_result.get("success"):
        reply = await stream_grounded_reply(
            active_llm=active_llm,
            task=task,
            tool_name=tool_name,
            args=args,
            result=exec_result.get("result"),
            attachments=attachments,
            reused=False,
            token_cb=state.get("token_callback"),
        )
    else:
        err = exec_result.get("error", "Unknown error")
        reply = f"The tool '{tool_name}' was registered, but runtime execution encountered an error: {err}"

    if user_id:
        succeeded = bool(exec_result.get("success"))
        await emit_agent_event(
            user_id=user_id,
            session_id=state.get("session_id", ""),
            event=AgentLifecycleEvent.TOOL_VERIFIED if succeeded else AgentLifecycleEvent.TOOL_FAILED,
            status="success" if succeeded else "failed",
            summary=f"Runtime execution of verified tool '{tool_name}' finished.",
            data={
                "tool_id": tool_id,
                "tool_name": tool_name,
                "code": state.get("generated_code", ""),
                "schema": schema,
                "tests": state.get("adversarial_tests", ""),
                "logs": state.get("sandbox_results", ""),
                "success": succeeded,
                "error": exec_result.get("error"),
            },
        )

    return {
        "missing_capability": "",
        "messages": [
            AIMessage(
                content=reply,
                additional_kwargs={
                    "forge_data": {
                        "is_tool_forged": True,
                        "tool_id": tool_id,
                        "tool_name": tool_name,
                        "arguments": args,
                        "result": exec_result.get("result"),
                        "execution_time_ms": exec_result.get("execution_time_ms", 0.0),
                        "tests_passed": state.get("tests_passed", True),
                    }
                }
            )
        ]
    }
