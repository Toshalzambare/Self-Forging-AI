"""
Payload extraction and normalization helpers for tool-generated downloadable files.
Supports `generated_files: [...]` and top-level `filename` + `*_base64` / `content` schemas.
"""
import base64
import json
import mimetypes
import os
import re
from typing import Any, Dict, List, Optional, Tuple

MAX_GENERATED_FILE_BYTES = 5 * 1024 * 1024  # 5 MB per file
MAX_FILES_PER_RUN = 10
_BINARY_EXTENSIONS = {
    ".xlsx", ".xls", ".docx", ".pptx", ".pdf", ".zip",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bin",
}
_BASE64_MAGIC_PREFIXES = ("UEsDB", "JVBERi", "iVBORw", "/9j/", "R0lGOD")


def _sanitize_filename(name: str) -> str:
    base = os.path.basename((name or "generated_file.txt").strip())
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .")
    return (cleaned or "generated_file.txt")[:180]


def _try_decode_base64_str(text: str, ext: str, mime_type: str) -> Optional[bytes]:
    compact = re.sub(r"\s+", "", text)
    if len(compact) < 16 or len(compact) % 4 != 0:
        return None
    is_binary_target = (
        ext in _BINARY_EXTENSIONS
        or mime_type.startswith(("application/vnd.", "application/pdf", "application/zip", "image/"))
        or compact.startswith(_BASE64_MAGIC_PREFIXES)
    )
    if not is_binary_target:
        return None
    try:
        return base64.b64decode(compact, validate=True)
    except Exception:
        return None


def _normalize_single_file_dict(parsed: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    fname = parsed.get("filename") or parsed.get("file_name")
    b64_keys = [k for k in parsed.keys() if k == "content_base64" or k.endswith("_base64")]
    text_keys = [
        k for k in ("file_content", "csv_content", "markdown_content", "html_content", "text_content", "content")
        if k in parsed
    ]
    if not b64_keys and not (fname and text_keys):
        return [], []

    strip_keys: List[str] = []
    entry: Dict[str, Any] = {}
    if b64_keys:
        k = b64_keys[0]
        entry["content_base64"] = parsed[k]
        strip_keys.append(k)
        if not fname:
            prefix = k.replace("_base64", "")
            ext = prefix if prefix and prefix not in ("content", "file") else "bin"
            fname = f"output.{ext}"
    else:
        k = text_keys[0]
        entry["content"] = parsed[k]
        strip_keys.append(k)

    entry["filename"] = fname or "output.txt"
    if "mime_type" in parsed:
        entry["mime_type"] = parsed["mime_type"]
    return [entry], strip_keys


def extract_generated_files(tool_result: Any) -> Tuple[List[Dict[str, Any]], Any]:
    """Extract generated files from a tool result and return (raw_files, compact_result)."""
    parsed = tool_result
    if isinstance(tool_result, str) and ("generated_files" in tool_result or "_base64" in tool_result):
        try:
            candidate = json.loads(tool_result)
            if isinstance(candidate, dict):
                parsed = candidate
        except Exception:
            return [], tool_result

    if not isinstance(parsed, dict):
        return [], tool_result

    strip_keys = ["generated_files"]
    raw_files = parsed.get("generated_files")
    if not isinstance(raw_files, list) or not raw_files:
        raw_files, top_strip = _normalize_single_file_dict(parsed)
        if not raw_files:
            return [], tool_result
        strip_keys = top_strip

    valid_files: List[Dict[str, Any]] = []
    file_summaries: List[str] = []
    for entry in raw_files[:MAX_FILES_PER_RUN]:
        if not isinstance(entry, dict):
            continue
        fname = _sanitize_filename(str(entry.get("filename") or "output.txt"))
        ext = os.path.splitext(fname)[1].lower()
        guessed_mime, _ = mimetypes.guess_type(fname)
        mime_type = str(entry.get("mime_type") or guessed_mime or "text/plain; charset=utf-8")[:120]
        b64 = entry.get("content_base64")
        raw_content = entry.get("content")

        data_bytes: Optional[bytes] = None
        if isinstance(b64, str) and b64:
            try:
                data_bytes = base64.b64decode(re.sub(r"\s+", "", b64), validate=True)
            except Exception:
                data_bytes = None
        elif raw_content is not None:
            if isinstance(raw_content, (bytes, bytearray)):
                data_bytes = bytes(raw_content)
            elif isinstance(raw_content, str):
                decoded = _try_decode_base64_str(raw_content, ext, mime_type)
                data_bytes = decoded if decoded is not None else raw_content.encode("utf-8")
            else:
                data_bytes = json.dumps(raw_content, indent=2, default=str).encode("utf-8")

        if data_bytes is None or len(data_bytes) > MAX_GENERATED_FILE_BYTES:
            continue

        valid_files.append({
            "filename": fname,
            "content_type": mime_type,
            "data_bytes": data_bytes,
            "size_bytes": len(data_bytes),
        })
        file_summaries.append(f"{fname} ({len(data_bytes)} bytes)")

    if not valid_files:
        return [], tool_result

    compact = {k: v for k, v in parsed.items() if k not in strip_keys}
    compact["downloadable_files_ready"] = file_summaries
    return valid_files, compact
