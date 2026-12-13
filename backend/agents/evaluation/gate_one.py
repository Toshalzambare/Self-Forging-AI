"""
Gate 1: Semantic & Schema Effectiveness Evaluator.
Validates code safety AST profiling, argument schema compatibility,
and contextual task alignment before granting tool reuse admission.
"""
import logging
import re
from typing import Tuple, Dict, Any, Optional
from registry.models import Tool
from sandbox.profiler import check_security

logger = logging.getLogger(__name__)

EFFECTIVENESS_THRESHOLD = 0.65


def evaluate_effectiveness(
    tool: Tool,
    current_task: str,
    arguments: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, float, str]:
    """
    Evaluate Gate 1 admission criteria.
    Returns: (is_admissible: bool, score: float, rationale: str)
    """
    args = arguments if isinstance(arguments, dict) else {}

    # 1. AST Security Profiling Check
    violations = check_security(tool.code)
    if violations:
        msg = f"Security profiling rejected tool '{tool.name}': " + "; ".join(violations)
        logger.warning(msg)
        return False, 0.0, msg

    # 2. Schema and Argument Compatibility
    schema = tool.schema_json if isinstance(tool.schema_json, dict) else {}
    params = schema.get("parameters") if isinstance(schema.get("parameters"), dict) else {}
    properties = (
        schema.get("properties")
        if isinstance(schema.get("properties"), dict)
        else (params.get("properties") if isinstance(params.get("properties"), dict) else {})
    ) or {}
    required_params = (
        schema.get("required")
        if isinstance(schema.get("required"), list)
        else (params.get("required") if isinstance(params.get("required"), list) else [])
    ) or []

    # Check for missing required parameters
    missing_required = [param for param in required_params if param not in args]
    if missing_required:
        msg = f"Missing required parameters for '{tool.name}': {missing_required}"
        logger.info(msg)
        return False, 0.35, msg

    # Calculate parameter coverage ratio (required params full weight; optional/default params compatible)
    if properties:
        has_req = isinstance(schema.get("required"), list) or isinstance(params.get("required"), list)
        req_set = set(required_params)
        matched_w = 0.0
        total_w = 0.0
        all_optional = True
        for p, meta in properties.items():
            is_opt = (has_req and p not in req_set) or (isinstance(meta, dict) and "default" in meta)
            if not is_opt:
                all_optional = False
            w = 0.25 if is_opt else 1.0
            total_w += w
            if p in args:
                matched_w += w
        if all_optional and matched_w == 0.0:
            param_score = 0.85
        else:
            param_score = min(1.0, (matched_w + 1.0) / (total_w + 1.0))
    else:
        # Zero-parameter tool
        param_score = 0.90

    # 3. Contextual Task Alignment
    task_clean = (current_task or "").lower()
    name_clean = tool.name.replace("_", " ").lower()
    desc_clean = (tool.description or "").lower()

    task_words = set(re.findall(r"[a-z0-9]+", task_clean))
    name_words = {w for w in tool.name.lower().split("_") if len(w) >= 3}
    if name_clean in task_clean or (name_words & task_words):
        context_score = 0.95
    elif any(token in task_words for token in desc_clean.split() if len(token) > 3):
        context_score = 0.80
    else:
        context_score = 0.60

    total_score = round((0.60 * param_score) + (0.40 * context_score), 3)
    is_admissible = total_score >= EFFECTIVENESS_THRESHOLD
    rationale = (
        f"Gate 1 passed (Score: {total_score:.3f})"
        if is_admissible
        else f"Gate 1 failed (Score: {total_score:.3f} < {EFFECTIVENESS_THRESHOLD})"
    )

    return is_admissible, total_score, rationale
