"""
Server-Sent Events (SSE) Protocol Formatter & Stream Recording Helpers.
Formats structured data and lifecycle events into standards-compliant SSE streams.
"""
import asyncio
import json
import time
from typing import Any, Dict, List, Optional


def format_sse(event: str, data: Any) -> str:
    """
    Format an event and payload into a standard SSE wire frame.
    Format:
        event: <event_name>
        data: <json_string>

    """
    if isinstance(data, (dict, list)):
        payload = json.dumps(data, ensure_ascii=False)
    else:
        payload = str(data)

    return f"event: {event}\ndata: {payload}\n\n"


class RecordingEventQueue(asyncio.Queue):
    """Async queue that records thinking logs and token state for persistence."""

    def __init__(self) -> None:
        super().__init__()
        self.thoughts: List[str] = []
        self.has_tokens: bool = False
        self.started_at: float = time.perf_counter()

    def _track(self, item: Any) -> None:
        if isinstance(item, dict):
            ev_type = item.get("type")
            payload = item.get("payload") or {}
            if ev_type == "thinking" and payload.get("thought"):
                self.thoughts.append(str(payload["thought"]))
            elif ev_type == "token" and payload.get("chunk"):
                self.has_tokens = True

    def put_nowait(self, item: Any) -> None:
        self._track(item)
        super().put_nowait(item)

    async def put(self, item: Any) -> None:
        self._track(item)
        await super().put(item)


def build_persisted_forge_data(
    final_state: Dict[str, Any],
    base_forge_data: Optional[Dict[str, Any]],
    queue: RecordingEventQueue,
    attachments: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Consolidate forged/reused tool artifacts, thinking trace, and attachments for DB persistence."""
    forge_data = dict(base_forge_data) if isinstance(base_forge_data, dict) else None

    if not forge_data and final_state.get("generated_code"):
        forge_data = {
            "is_tool_forged": True,
            "code": final_state.get("generated_code"),
            "schema": final_state.get("generated_schema"),
            "tests": final_state.get("adversarial_tests"),
            "sandbox_results": final_state.get("sandbox_results"),
            "tests_passed": final_state.get("tests_passed"),
            "repair_attempts": final_state.get("repair_attempts"),
            "tool_id": final_state.get("registered_tool_id"),
            "tool_name": final_state.get("registered_tool_name") or final_state.get("registered_tool_id"),
        }
    elif forge_data:
        if "code" not in forge_data and final_state.get("generated_code"):
            forge_data["code"] = final_state.get("generated_code")
        if "schema" not in forge_data and final_state.get("generated_schema"):
            forge_data["schema"] = final_state.get("generated_schema")
        if "tests" not in forge_data and final_state.get("adversarial_tests"):
            forge_data["tests"] = final_state.get("adversarial_tests")
        if "sandbox_results" not in forge_data and final_state.get("sandbox_results"):
            forge_data["sandbox_results"] = final_state.get("sandbox_results")
        if "tool_name" not in forge_data and final_state.get("registered_tool_name"):
            forge_data["tool_name"] = final_state.get("registered_tool_name")

    thinking_log = "\n".join(queue.thoughts).strip()
    if thinking_log or attachments:
        forge_data = forge_data or {}
        if thinking_log:
            forge_data["thinking_log"] = thinking_log
            forge_data["thinking_duration_ms"] = round((time.perf_counter() - queue.started_at) * 1000)
        if attachments:
            forge_data["attachments"] = attachments

    return forge_data
