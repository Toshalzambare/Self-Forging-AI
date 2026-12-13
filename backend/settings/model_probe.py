"""
Live Provider Readiness Probe.
Concurrently verifies which gateway providers/models actually respond with HTTP 200
so dead/unconfigured bridges (503/401) are never auto-selected as defaults.
"""
import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx

from agents.llm import _is_local_or_lan

_PROBE_CACHE: Dict[str, Tuple[float, Dict[str, Dict[str, Any]]]] = {}
_CACHE_TTL_SECONDS = 120.0


def _pick_probe_candidates(group_models: List[Dict[str, Any]]) -> List[str]:
    """Choose up to 3 representative chat model IDs to test a provider group."""
    ids = [m["id"] for m in group_models if not m["id"].lower().startswith("no-think/")]
    if not ids:
        ids = [m["id"] for m in group_models]

    # Prefer well-known mid/stable tags (e.g., 4.5 / haiku / sonnet-4.5 / flash / deepseek) before bleeding-edge aliases
    preferred = [
        mid for mid in ids
        if any(k in mid.lower() for k in ("4.5", "4-5", "4-6", "haiku", "deepseek", "gpt-oss", "flash"))
    ]
    ordered = preferred + [mid for mid in ids if mid not in preferred]
    return ordered[:3]


async def probe_single_model(base_url: str, api_key: str, model_id: str) -> Tuple[bool, str]:
    """Send a minimal completion probe (max_tokens=16) to check if a model is live."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        async with httpx.AsyncClient(
            timeout=5.0,
            trust_env=not _is_local_or_lan(base_url),
        ) as client:
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": model_id,
                    "messages": [{"role": "user", "content": "hi"}],
                    "max_tokens": 16,
                },
            )
            if resp.status_code == 200:
                return True, "Ready"
            return False, f"HTTP {resp.status_code}: {resp.text[:160]}"
    except Exception as exc:
        return False, str(exc)


async def probe_provider_readiness(
    base_url: str,
    api_key: str,
    models: List[Dict[str, Any]],
    force_refresh: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """
    Probe each unique chat provider group in parallel and cache status briefly.
    Returns { owned_by: {"ready": bool, "verified_model": Optional[str], "reason": str} }.
    """
    cache_key = f"{base_url}:{len(models)}"
    cached = None if force_refresh else _PROBE_CACHE.get(cache_key)
    if cached and (time.monotonic() - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    groups: Dict[str, List[Dict[str, Any]]] = {}
    for m in models:
        if m.get("is_chat_candidate"):
            groups.setdefault(m.get("owned_by", "provider"), []).append(m)

    async def _probe_group(owner: str, items: List[Dict[str, Any]]) -> Tuple[str, Dict[str, Any]]:
        candidates = _pick_probe_candidates(items)
        last_err = "No candidates"
        for cid in candidates:
            ok, msg = await probe_single_model(base_url, api_key, cid)
            if ok:
                return owner, {"ready": True, "verified_model": cid, "reason": "Ready"}
            last_err = msg
        return owner, {"ready": False, "verified_model": None, "reason": last_err}

    tasks = [_probe_group(owner, items) for owner, items in groups.items()]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    status_map: Dict[str, Dict[str, Any]] = {}
    for res in results:
        if isinstance(res, tuple):
            status_map[res[0]] = res[1]

    _PROBE_CACHE[cache_key] = (time.monotonic(), status_map)
    return status_map
