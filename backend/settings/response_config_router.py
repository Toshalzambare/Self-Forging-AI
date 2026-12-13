"""
Response Length & Token Budget Settings Router.
Provides dynamic Low / Mid / High presets plus custom manual token limits
per authenticated user, shared across UI, Settings API, and LangGraph runtime.
"""
from typing import Dict, Any, Literal, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from auth.dependencies import get_current_user
from config import config
from registry.models import User

router = APIRouter(prefix="/api/settings", tags=["settings-llm"])

_USER_RESPONSE_PREFS: Dict[str, Dict[str, Any]] = {}

_DESCRIPTIONS = {
    "low": "Concise summary & direct answer",
    "mid": "Balanced details, structured tables & key takeaways",
    "high": "In-depth comprehensive breakdown covering all items & nuances",
}


def get_response_presets() -> Dict[str, int]:
    """Return dynamic token budgets for low, mid, and high categories from config."""
    return {
        "low": int(config.LLM_TOKENS_LOW),
        "mid": int(config.LLM_TOKENS_MID),
        "high": int(config.LLM_TOKENS_HIGH),
    }


def clamp_tokens(tokens: int) -> int:
    lo = int(config.LLM_MIN_TOKENS_LIMIT)
    hi = int(config.LLM_MAX_TOKENS_LIMIT)
    return max(lo, min(hi, int(tokens)))


def infer_prompt_tier(detail_level: str, max_tokens: int) -> str:
    """Resolve effective prompt verbosity tier ('low'|'mid'|'high') from level & token cap."""
    lvl = (detail_level or "").strip().lower()
    if lvl in ("low", "mid", "high"):
        return lvl
    presets = get_response_presets()
    low_edge = (presets["low"] + presets["mid"]) // 2
    high_edge = (presets["mid"] + presets["high"]) // 2
    if max_tokens <= low_edge:
        return "low"
    if max_tokens < high_edge:
        return "mid"
    return "high"


def resolve_user_response_settings(
    user_id: Optional[str] = None,
    override_detail: Optional[str] = None,
    override_max_tokens: Optional[int] = None,
) -> Tuple[str, int, str]:
    """Return (detail_level, effective_max_tokens, prompt_tier) honoring per-request or user prefs."""
    presets = get_response_presets()
    saved = _USER_RESPONSE_PREFS.get(str(user_id)) if user_id else None

    default_level = (saved or {}).get("detail_level") or config.LLM_DEFAULT_DETAIL_LEVEL
    if default_level not in ("low", "mid", "high", "custom"):
        default_level = "mid"
    default_tokens = (saved or {}).get("max_tokens") or presets.get(default_level, presets["mid"])

    raw_lvl = (override_detail or "").strip().lower()
    if override_max_tokens is not None:
        eff_tokens = clamp_tokens(override_max_tokens)
        if raw_lvl in ("low", "mid", "high") and eff_tokens == presets.get(raw_lvl):
            eff_lvl = raw_lvl
        else:
            matched = next((k for k, v in presets.items() if v == eff_tokens), None)
            eff_lvl = matched or "custom"
    elif raw_lvl in ("low", "mid", "high"):
        eff_lvl = raw_lvl
        eff_tokens = clamp_tokens(presets[raw_lvl])
    else:
        eff_lvl = default_level
        eff_tokens = clamp_tokens(default_tokens)

    return eff_lvl, eff_tokens, infer_prompt_tier(eff_lvl, eff_tokens)


def build_response_settings_payload(user_id: Optional[str] = None) -> Dict[str, Any]:
    lvl, tokens, tier = resolve_user_response_settings(user_id=user_id)
    presets = get_response_presets()
    return {
        "detail_level": lvl,
        "max_tokens": tokens,
        "effective_detail_tier": tier,
        "presets": presets,
        "limits": {
            "min": int(config.LLM_MIN_TOKENS_LIMIT),
            "max": int(config.LLM_MAX_TOKENS_LIMIT),
            "forge_floor": int(config.LLM_FORGE_MAX_TOKENS),
        },
        "descriptions": dict(_DESCRIPTIONS),
    }


class ResponseSettingsUpdate(BaseModel):
    detail_level: Optional[Literal["low", "mid", "high", "custom"]] = None
    max_tokens: Optional[int] = Field(None, ge=128, le=65536)


@router.get("/llm")
async def get_llm_response_settings(current_user: User = Depends(get_current_user)):
    """Retrieve active reply token budget, preset thresholds, and detail preferences."""
    return build_response_settings_payload(user_id=str(current_user.id))


@router.patch("/llm")
async def update_llm_response_settings(
    req: ResponseSettingsUpdate,
    current_user: User = Depends(get_current_user),
):
    """Update user's reply detail category (low/mid/high) or custom manual max_tokens."""
    presets = get_response_presets()
    lo = int(config.LLM_MIN_TOKENS_LIMIT)
    hi = int(config.LLM_MAX_TOKENS_LIMIT)

    if req.max_tokens is not None and (req.max_tokens < lo or req.max_tokens > hi):
        raise HTTPException(
            status_code=422,
            detail=f"max_tokens must be between {lo} and {hi}.",
        )

    uid = str(current_user.id)
    if req.detail_level in ("low", "mid", "high") and req.max_tokens is None:
        final_lvl = req.detail_level
        final_tokens = clamp_tokens(presets[final_lvl])
    elif req.max_tokens is not None:
        final_tokens = clamp_tokens(req.max_tokens)
        matched = next((k for k, v in presets.items() if v == final_tokens), None)
        final_lvl = matched or "custom"
    elif req.detail_level == "custom":
        raise HTTPException(status_code=422, detail="max_tokens is required when detail_level is 'custom'.")
    else:
        return build_response_settings_payload(user_id=uid)

    _USER_RESPONSE_PREFS[uid] = {"detail_level": final_lvl, "max_tokens": final_tokens}
    return build_response_settings_payload(user_id=uid)
