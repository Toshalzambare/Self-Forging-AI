"""
Resilient JSON extraction utility for LLM agent outputs.
Extracts valid JSON objects from markdown fences, conversational preambles,
and dirty LLM generation traces.
"""
import re
import json
from typing import Any, Dict, Optional


class JSONExtractionError(ValueError):
    """Raised when JSON cannot be extracted or parsed from LLM output."""
    def __init__(self, message: str, raw_text: str = ""):
        super().__init__(message)
        self.raw_text = raw_text


def _find_balanced_json(text: str) -> Optional[str]:
    """
    Locates the outermost balanced { ... } block in text,
    ignoring braces inside quoted strings.
    """
    start_idx = text.find("{")
    if start_idx == -1:
        return None

    in_string = False
    escape = False
    depth = 0
    candidate_start = -1

    for i in range(start_idx, len(text)):
        char = text[i]

        if escape:
            escape = False
            continue

        if char == "\\":
            if in_string:
                escape = True
            continue

        if char == '"':
            in_string = not in_string
            continue

        if not in_string:
            if char == "{":
                if depth == 0:
                    candidate_start = i
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0 and candidate_start != -1:
                    return text[candidate_start : i + 1]

    return None


def _repair_triple_quoted_json(raw: str) -> str:
    """Convert Python-style triple-quoted values inside JSON (e.g. \"\"\"...\"\"\") into valid JSON strings."""
    if '"""' not in raw and "'''" not in raw:
        return raw

    def _repl(match: re.Match) -> str:
        inner = match.group(1)
        if inner.startswith("\r\n"):
            inner = inner[2:]
        elif inner.startswith("\n"):
            inner = inner[1:]
        return ": " + json.dumps(inner)

    fixed = re.sub(r':\s*"""([\s\S]*?)"""(?=\s*(?:,\s*"[A-Za-z0-9_]+"|\}))', _repl, raw)
    fixed = re.sub(r":\s*'''([\s\S]*?)'''(?=\s*(?:,\s*\"[A-Za-z0-9_]+\"|\}))", _repl, fixed)
    return fixed


def _loads_tolerant(candidate: str) -> Optional[Dict[str, Any]]:
    """Try strict=False json.loads directly, then after repairing triple-quoted JSON values."""
    for attempt in (candidate, _repair_triple_quoted_json(candidate)):
        try:
            parsed = json.loads(attempt, strict=False)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return None


def extract_code_fallback(text: str, marker: str = "") -> str:
    """Extract raw Python code from a ```python fence if LLM omitted JSON wrapper."""
    if not text or not isinstance(text, str):
        return ""
    match = re.search(r"```python\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
    if match:
        code = match.group(1).strip()
        if not marker or marker in code:
            return code
    return ""


def extract_json_from_text(text: str) -> Dict[str, Any]:
    """
    Extracts and parses a JSON object from text.
    Handles markdown fences (```json ... ```), triple-quoted values, raw objects, and preambles.
    """
    if not text or not isinstance(text, str):
        raise JSONExtractionError("Empty or non-string input provided for JSON extraction.", raw_text=str(text))

    cleaned = text.strip()

    # 1. First, attempt to match markdown code blocks ```json ... ``` or ``` ... ```
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if fence_match:
        fence_content = fence_match.group(1).strip()
        parsed = _loads_tolerant(fence_content)
        if parsed is not None:
            return parsed

    # 2. Direct JSON decode if entire string is valid JSON
    parsed = _loads_tolerant(cleaned)
    if parsed is not None:
        return parsed

    # 3. Balanced brace extraction
    balanced_candidate = _find_balanced_json(cleaned)
    if balanced_candidate:
        parsed = _loads_tolerant(balanced_candidate)
        if parsed is not None:
            return parsed

    # 4. Fallback: regex search for outermost curly braces
    regex_match = re.search(r"(\{[\s\S]*\})", cleaned)
    if regex_match:
        candidate = regex_match.group(1).strip()
        parsed = _loads_tolerant(candidate)
        if parsed is not None:
            return parsed

    snippet = (text[:120] + "...") if len(text) > 120 else text
    raise JSONExtractionError(
        f"Failed to extract valid JSON object from LLM response snippet: '{snippet}'",
        raw_text=text,
    )
