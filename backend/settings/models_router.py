"""
Live Model Discovery & User Model Lock Router.
Queries the connected OpenAI-compatible gateway (/models) and pins the user's exact selected model.
"""
import logging
from typing import Dict, Any, List, Optional, Tuple
import httpx
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from auth.dependencies import get_current_user
from config import config
from agents.llm import _is_local_or_lan
from registry.database import get_db_session
from registry.models import User
from registry.repository import RegistryRepository
from settings.model_probe import probe_single_model

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings-models"])

# Per-user locked model choice (authoritative runtime pin when request omits model)
_USER_LOCKED_MODELS: Dict[str, str] = {}


class ActiveModelUpdate(BaseModel):
    model: str = Field(..., min_length=1, max_length=255)


def get_user_selected_model(user_id: Optional[str]) -> str:
    """Return the exact model ID locked by this user, or empty string if unset."""
    if not user_id:
        return ""
    return _USER_LOCKED_MODELS.get(str(user_id), "")


_CLI_BRIDGE_OWNERS = {
    "devin-cli-agentic",
    "codex-app-server",
    "cloudflare-playground",
    "duckduckgo-web",
    "minimax-code",
}


def _is_combo_model(model_id: str, owned_by: str) -> bool:
    low_id = (model_id or "").lower()
    low_owner = (owned_by or "").lower()
    return low_owner == "combo" or low_id == "auto" or low_id.startswith("auto/")


def _is_non_chat_model(model_id: str, owned_by: str) -> bool:
    low_id = (model_id or "").lower()
    low_owner = (owned_by or "").lower()
    return (
        low_owner in ("aihorde", "veoaifree-web")
        or low_id.startswith(("aihorde/", "veo-", "veoaifree-web/"))
    )


async def _resolve_user_gateway(db: AsyncSession, user_id: str) -> Tuple[str, str]:
    """Resolve the active endpoint URL and API key for this user (local Ollama or gateway)."""
    if config.USE_LOCAL_OLLAMA:
        return (config.OLLAMA_BASE_URL or "http://localhost:11434/v1").strip(), (config.OLLAMA_API_KEY or "ollama")

    base_url = (config.OMNIROUTE_BASE_URL or "").strip()
    api_key = config.OMNIROUTE_API_KEY or ""

    try:
        providers = await RegistryRepository.list_providers(db, user_id=user_id)
        omni = next((p for p in providers if "omniroute" in p.id.lower() and p.is_active), None)
        if omni:
            if omni.base_url and omni.base_url.strip():
                base_url = omni.base_url.strip()
            if omni.api_key and omni.api_key.strip():
                api_key = omni.api_key.strip()
    except Exception as exc:
        logger.debug("Using configured env gateway fallback: %s", str(exc))

    return base_url, api_key


async def fetch_connected_models(base_url: str, api_key: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Fetch live model list from OpenAI-compatible /models endpoint."""
    if not base_url:
        return [], "No LLM gateway base URL configured."

    models_url = f"{base_url.rstrip('/')}/models"
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        async with httpx.AsyncClient(
            timeout=8.0,
            trust_env=not _is_local_or_lan(base_url),
        ) as client:
            resp = await client.get(models_url, headers=headers)
            if resp.status_code != 200:
                return [], f"Gateway returned HTTP {resp.status_code}: {resp.text[:200]}"
            payload = resp.json()
    except Exception as exc:
        return [], f"Could not reach connected gateway at {base_url}: {str(exc)}"

    raw_items = (payload.get("data") or []) if isinstance(payload, dict) else []
    parsed: List[Dict[str, Any]] = []
    seen = set()

    for item in raw_items:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        owned_by = str(item.get("owned_by") or "provider").strip()
        is_combo = _is_combo_model(mid, owned_by)
        parsed.append({
            "id": mid,
            "owned_by": owned_by,
            "is_combo": is_combo,
            "is_chat_candidate": (not is_combo) and (not _is_non_chat_model(mid, owned_by)),
            "context_length": item.get("context_length"),
        })

    # Sort exact pinned chat models first, then other pinned models, then combos
    parsed.sort(key=lambda m: (m["is_combo"], not m["is_chat_candidate"], m["id"].lower()))
    return parsed, None


@router.get("/models")
async def list_connected_models(
    refresh: bool = False,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Fetch available models live from either local Ollama (USE_LOCAL_OLLAMA=true)
    or the user's connected LLM gateway (/models).
    Never sends unprompted chat completion requests on page load.
    """
    user_id = str(current_user.id)
    mode = "ollama" if config.USE_LOCAL_OLLAMA else "gateway"
    base_url, api_key = await _resolve_user_gateway(db, user_id)
    models, err = await fetch_connected_models(base_url, api_key)

    verified_models = []
    for m in models:
        owner = (m.get("owned_by") or "").lower()
        if mode == "ollama":
            verified_models.append({**m, "owned_by": "ollama", "is_combo": False, "is_available": True, "status_reason": ""})
        else:
            is_cli_bridge = owner in _CLI_BRIDGE_OWNERS
            is_avail = (not m.get("is_combo", False)) and (not is_cli_bridge)
            verified_models.append({**m, "is_available": is_avail, "status_reason": ""})

    # Sort direct/API-backed chat models first, then CLI bridges, then combos
    verified_models.sort(
        key=lambda m: (
            m.get("is_combo", False),
            not m.get("is_available", False),
            not m.get("is_chat_candidate", False),
            "no-think/" in m["id"].lower(),
            m["id"].lower(),
        )
    )

    locked = _USER_LOCKED_MODELS.get(user_id, "")
    env_model = (config.active_llm_model() or "").strip()

    if mode == "ollama" and verified_models:
        model_ids = [m["id"] for m in verified_models]
        if locked and locked in model_ids:
            default_model = locked
        elif env_model and env_model in model_ids:
            default_model = env_model
        else:
            default_model = model_ids[0]
    else:
        preferred_chat = [
            m["id"]
            for m in verified_models
            if m.get("is_available") and m.get("is_chat_candidate") and not m["id"].lower().startswith("no-think/")
        ]
        all_pinned = [m["id"] for m in verified_models if not m.get("is_combo")]

        default_model = locked
        if not default_model:
            if env_model and env_model.lower() not in ("auto", "omniroute auto", "default"):
                default_model = env_model
            elif preferred_chat:
                default_model = preferred_chat[0]
            elif all_pinned:
                default_model = all_pinned[0]
            elif verified_models:
                default_model = verified_models[0]["id"]
            else:
                default_model = env_model

    if mode == "ollama" and not verified_models and not err:
        err = (
            f"Ollama is connected at {base_url}, but no downloaded models are ready yet. "
            f"Finish pulling '{env_model or 'qwen2.5-coder:7b'}' then click Refresh."
        )

    return {
        "mode": mode,
        "endpoint": base_url,
        "models": verified_models,
        "selected_model": locked,
        "default_model": default_model,
        "error": err,
    }


@router.post("/models/test")
async def test_single_model(
    req: ActiveModelUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Test whether a specific model ID responds cleanly before locking it."""
    base_url, api_key = await _resolve_user_gateway(db, str(current_user.id))
    ok, msg = await probe_single_model(base_url, api_key, req.model.strip())
    return {"model": req.model.strip(), "ok": ok, "message": msg}


@router.post("/model")
async def set_active_model(
    req: ActiveModelUpdate,
    current_user: User = Depends(get_current_user),
):
    """Pin the user's exact selected model so all agent nodes use it exclusively."""
    chosen = req.model.strip()
    _USER_LOCKED_MODELS[str(current_user.id)] = chosen
    return {"status": "locked", "selected_model": chosen}
