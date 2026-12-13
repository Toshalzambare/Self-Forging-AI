import ipaddress
import os
import urllib.parse
import httpx
from langchain_openai import ChatOpenAI
from config import config


def _is_local_or_lan(url: str) -> bool:
    """Return True when base_url targets localhost or a private LAN IP so env proxies are bypassed."""
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").strip().lower()
        if not host or host in ("localhost", "::1"):
            return True
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


def normalize_model_name(model: str | None) -> str:
    """
    Preserve the user's exact selected model identifier without switching or rewriting.
    Only falls back to configured default when unset or holding legacy UI placeholders.
    """
    raw = (model or "").strip()
    if not raw or raw.lower() in ("default", "omniroute auto"):
        return (config.active_llm_model() or "").strip()
    return raw


def get_llm(
    temperature: float = 0.0,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
) -> ChatOpenAI:
    """Instantiate a ChatOpenAI client pinned strictly to the requested model."""
    model_name = normalize_model_name(model)
    target_url = (base_url or config.active_llm_base_url()).strip()
    target_key = api_key if api_key is not None else config.active_llm_api_key()
    req_timeout = config.active_llm_timeout()

    client_kwargs = {}
    if _is_local_or_lan(target_url):
        client_kwargs["http_client"] = httpx.Client(trust_env=False, timeout=req_timeout)
        client_kwargs["http_async_client"] = httpx.AsyncClient(trust_env=False, timeout=req_timeout)

    return ChatOpenAI(
        base_url=target_url,
        api_key=target_key,
        model=model_name,
        temperature=temperature,
        timeout=req_timeout,
        max_retries=config.LLM_MAX_RETRIES,
        **client_kwargs,
    )


# Default singleton instance (temperature=0.0 for deterministic agent tasks)
llm = get_llm(temperature=0.0)


def resolve_llm(module_llm, model_override: str | None = None):
    """Honor test-patched module LLM mocks before dynamically instantiating a model override."""
    if hasattr(module_llm, "mock_calls") or not isinstance(module_llm, ChatOpenAI):
        return module_llm
    if model_override:
        return get_llm(model=model_override)
    return module_llm

