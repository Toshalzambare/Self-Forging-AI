"""
Runtime Tool Execution Helper.
Executes forged and verified tools and synthesizes grounded agent responses.
"""
from agents.nodes.reply_streamer import (
    build_depth_instruction,
    stream_direct_answer,
    stream_grounded_reply,
    stream_words_to_callback,
)
import logging
import sys
from typing import Dict, Any, List, Optional
from agents.state import AgentState
from langchain_openai import ChatOpenAI
from agents.llm import llm, get_llm
from agents.execution.tool_runner import execute_tool, extract_tool_arguments
from agents.research.query_research import hydrate_web_articles_in_args
from storage.generated_files import persist_tool_generated_files
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from observability import emit_agent_event, AgentLifecycleEvent

logger = logging.getLogger(__name__)


def resolve_active_llm(model_override: Optional[str], max_tokens: Optional[int] = None):
    """Resolve the active LLM while preserving unit-test mock patches on core/runtime_exec."""
    core_mod = sys.modules.get("agents.nodes.core")
    if core_mod and hasattr(core_mod, "llm") and (hasattr(core_mod.llm, "mock_calls") or not isinstance(core_mod.llm, ChatOpenAI)):
        return core_mod.llm
    if hasattr(llm, "mock_calls") or not isinstance(llm, ChatOpenAI):
        return llm
    if model_override or (isinstance(max_tokens, int) and max_tokens > 0):
        return get_llm(model=model_override, max_tokens=max_tokens)
    return llm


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
    args = hydrate_web_articles_in_args(args, schema, state.get("web_results") or [])
    logger.info("Executing runtime tool '%s' with args: %s", tool_id, args)

    # 2. Invoke tool callable
    exec_result = await execute_tool(user_id=user_id, tool_id_or_name=tool_id, arguments=args)

    # 3. Persist any downloadable files returned in-memory by the tool
    generated_files = []
    compact_result = exec_result.get("result")
    if exec_result.get("success"):
        generated_files, compact_result = await persist_tool_generated_files(
            user_id=user_id,
            conversation_id=state.get("session_id"),
            tool_result=exec_result.get("result"),
        )

    # 4. Synthesize grounded final response using active model & dynamic token budget
    active_llm = resolve_active_llm(state.get("model"), max_tokens=state.get("response_max_tokens"))
    if exec_result.get("success"):
        reply = await stream_grounded_reply(
            active_llm=active_llm,
            task=task,
            tool_name=tool_name,
            args=args,
            result=compact_result,
            attachments=attachments,
            reused=False,
            token_cb=state.get("token_callback"),
            detail_level=state.get("response_detail_level"),
            max_tokens=state.get("response_max_tokens"),
            model_name=state.get("model"),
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
                        "result": compact_result if generated_files else exec_result.get("result"),
                        "generated_files": generated_files,
                        "execution_time_ms": exec_result.get("execution_time_ms", 0.0),
                        "tests_passed": state.get("tests_passed", True),
                    }
                }
            )
        ]
    }


async def try_reuse_registered_tool(
    state: AgentState,
    task_prompt: str,
    effective_doc_ctx: str,
    web_items: List[dict],
) -> tuple[Optional[dict], Optional[dict]]:
    """
    Search registry for an existing matching tool, evaluate via Dual-Gate, and execute it.
    Returns (reused_result_state_or_None, base_tool_context_or_None).
    """
    user_id = state.get("user_id")
    session_id = state.get("session_id", "")
    model_override = state.get("model")
    base_tool_ctx = None

    try:
        from registry.database import get_db
        from agents.search.hybrid_search import HybridToolSearcher
        from agents.evaluation.dual_gate import DualGateEngine
        from registry.mcp_manager import dynamic_mcp_registry

        async with get_db() as db:
            match = await HybridToolSearcher.search(db=db, task=task_prompt, user_id=user_id)
            if match is None:
                partial = await HybridToolSearcher.search(db=db, task=task_prompt, user_id=user_id, threshold=0.40)
                if partial is not None:
                    pt = partial.tool
                    base_tool_ctx = {"id": str(pt.id), "name": pt.name, "description": pt.description, "code": pt.code, "schema": pt.schema_json}
                return None, base_tool_ctx

            tool = match.tool
            logger.info("Hybrid Search found tool '%s' (Score: %.4f). Running Dual-Gate.", tool.name, match.score)
            reuse_task = f"{task_prompt}\n\nDocument Context:\n{effective_doc_ctx}" if effective_doc_ctx else task_prompt
            args = await extract_tool_arguments(
                user_task=reuse_task, tool_name=tool.name, schema=tool.schema_json, model=model_override
            )
            args = hydrate_web_articles_in_args(args, tool.schema_json, web_items)
            admitted, gate_msg = await DualGateEngine.evaluate_tool_reuse(
                db=db, tool=tool, task=task_prompt, arguments=args
            )
            if not admitted:
                logger.warning("Tool '%s' rejected by Dual-Gate: %s. Passing as base tool to forge.", tool.name, gate_msg)
                return None, {"id": str(tool.id), "name": tool.name, "description": tool.description, "code": tool.code, "schema": tool.schema_json}

            dynamic_mcp_registry.register_dynamic_tool(
                user_id=tool.user_id, tool_id=tool.id, name=tool.name, code=tool.code, schema=tool.schema_json
            )
            exec_result = await execute_tool(user_id=user_id, tool_id_or_name=tool.id, arguments=args)

            generated_files = []
            compact_res = exec_result.get("result")
            if exec_result.get("success"):
                generated_files, compact_res = await persist_tool_generated_files(
                    user_id=user_id, conversation_id=session_id, tool_result=exec_result.get("result")
                )
                if user_id:
                    await emit_agent_event(
                        user_id=user_id, session_id=session_id,
                        event=AgentLifecycleEvent.TOOL_REUSED, status="success",
                        summary=f"Reused verified tool '{tool.name}' (Gate score: {tool.gate_score:.2f}).",
                        data={
                            "tool_name": tool.name, "tool_id": str(tool.id),
                            "code": tool.code, "schema": tool.schema_json, "tests": tool.tests_code,
                            "thought": f"Matched existing tool '{tool.name}' (Hybrid score {match.score:.2f}). Dual-Gate verified & executed.",
                        },
                    )
                reply_llm = resolve_active_llm(model_override, max_tokens=state.get("response_max_tokens"))
                reply = await stream_grounded_reply(
                    active_llm=reply_llm, task=task_prompt, tool_name=tool.name, args=args,
                    result=compact_res, attachments=state.get("attachments") or [], reused=True,
                    token_cb=state.get("token_callback"), detail_level=state.get("response_detail_level"),
                    max_tokens=state.get("response_max_tokens"), model_name=model_override,
                )
            else:
                err = exec_result.get("error", "Unknown error")
                if user_id:
                    await emit_agent_event(
                        user_id=user_id, session_id=session_id,
                        event=AgentLifecycleEvent.TOOL_REUSED, status="failed",
                        summary=f"Reused tool '{tool.name}' failed: {err}",
                        data={"tool_name": tool.name, "tool_id": str(tool.id), "error": err},
                    )
                await DualGateEngine.record_runtime_failure(db, tool, err)
                reply = f"Matched tool '{tool.name}' from your registry, but runtime execution encountered an error: {err}"

            return {
                "missing_capability": "",
                "messages": [
                    AIMessage(
                        content=reply,
                        additional_kwargs={
                            "forge_data": {
                                "is_tool_reused": True, "tool_id": tool.id, "tool_name": tool.name,
                                "code": tool.code, "schema": tool.schema_json, "tests": tool.tests_code,
                                "match_score": match.score, "gate_score": tool.gate_score, "reuse_count": tool.reuse_count,
                                "arguments": args,
                                "result": exec_result.get("result") if not generated_files else compact_res,
                                "generated_files": generated_files,
                                "execution_time_ms": exec_result.get("execution_time_ms", 0.0),
                            }
                        },
                    )
                ],
            }, None
    except Exception as e:
        logger.warning("Hybrid Tool Search encountered error: %s", str(e), exc_info=True)
        return None, base_tool_ctx
