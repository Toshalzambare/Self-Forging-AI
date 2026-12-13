"""
Tests for Live Model Discovery & Strict Model Pinning.
Verifies:
1. normalize_model_name never rewrites/switches pinned models into auto/* combos.
2. get_llm passes exact model name and sets trust_env=False clients for LAN/localhost URLs.
3. GET /api/settings/models returns live models sorted with pinned chat models first and picks non-combo default.
4. POST /api/settings/model locks the user's selected model cleanly.
"""
import os
import sys
import uuid
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from httpx import AsyncClient, ASGITransport

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from config import config
from main import app
from auth.dependencies import get_current_user
from agents.llm import normalize_model_name, get_llm, _is_local_or_lan
from settings.models_router import get_user_selected_model, _USER_LOCKED_MODELS, fetch_connected_models


def test_strict_no_model_rewriting():
    """User-selected models must be preserved verbatim without switching to auto/* combos."""
    assert normalize_model_name("dva/claude-sonnet-4-6") == "dva/claude-sonnet-4-6"
    assert normalize_model_name("claude-3-5-haiku-20241022") == "claude-3-5-haiku-20241022"
    assert normalize_model_name("best-coding") == "best-coding"
    assert normalize_model_name("cfp/qwen/qwen2.5-coder-32b-instruct") == "cfp/qwen/qwen2.5-coder-32b-instruct"


def test_local_or_lan_detection_and_client_pinning():
    """Verify LAN/localhost endpoints bypass env proxies and keep exact model."""
    assert _is_local_or_lan("http://192.168.1.8:20128/v1") is True
    assert _is_local_or_lan("http://localhost:20128/v1") is True
    assert _is_local_or_lan("https://api.openai.com/v1") is False

    client = get_llm(model="dva/claude-sonnet-4-6")
    assert client.model_name == "dva/claude-sonnet-4-6"


@pytest.mark.asyncio
async def test_models_endpoint_and_locking():
    """Verify /api/settings/models fetches live list and /api/settings/model pins exact choice."""
    test_user = MagicMock()
    test_user.id = uuid.uuid4()
    uid = str(test_user.id)
    _USER_LOCKED_MODELS.pop(uid, None)

    sample_models = [
        {"id": "auto/glm", "owned_by": "combo", "is_combo": True, "is_chat_candidate": False, "context_length": 1000000},
        {"id": "kr/claude-sonnet-4.5", "owned_by": "kiro", "is_combo": False, "is_chat_candidate": True, "context_length": 200000},
    ]

    app.dependency_overrides[get_current_user] = lambda: test_user
    try:
        with patch.object(config, "USE_LOCAL_OLLAMA", False), \
             patch.object(config, "OMNIROUTE_MODEL", "auto"), \
             patch("settings.models_router._resolve_user_gateway", AsyncMock(return_value=("http://192.168.1.8:20128/v1", "sk-test"))), \
             patch("settings.models_router.fetch_connected_models", AsyncMock(return_value=([sample_models[1], sample_models[0]], None))):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                res = await ac.get("/api/settings/models")
                assert res.status_code == 200
                data = res.json()
                assert data["endpoint"] == "http://192.168.1.8:20128/v1"
                # Default must pick non-combo direct chat model cleanly without running completion probes
                assert data["default_model"] == "kr/claude-sonnet-4.5"
                assert data["models"][0]["is_available"] is True

                # Test single-model probe endpoint
                with patch("settings.models_router.probe_single_model", AsyncMock(return_value=(True, "Ready"))):
                    probe_res = await ac.post("/api/settings/models/test", json={"model": "kr/claude-sonnet-4.5"})
                    assert probe_res.status_code == 200
                    assert probe_res.json()["ok"] is True

                # Lock specific model
                lock_res = await ac.post("/api/settings/model", json={"model": "kr/claude-sonnet-4.5"})
                assert lock_res.status_code == 200
                assert lock_res.json()["selected_model"] == "kr/claude-sonnet-4.5"
                assert get_user_selected_model(uid) == "kr/claude-sonnet-4.5"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        _USER_LOCKED_MODELS.pop(uid, None)


@pytest.mark.asyncio
async def test_local_ollama_mode_routing_and_discovery():
    """Verify USE_LOCAL_OLLAMA=true routes to Ollama, discovers installed models, and handles data=null."""
    test_user = MagicMock()
    test_user.id = uuid.uuid4()
    uid = str(test_user.id)
    _USER_LOCKED_MODELS.pop(uid, None)

    app.dependency_overrides[get_current_user] = lambda: test_user
    try:
        ollama_models = [
            {"id": "llama3.2:3b", "owned_by": "library", "is_combo": False, "is_chat_candidate": True, "context_length": None},
            {"id": "qwen2.5-coder:7b", "owned_by": "library", "is_combo": False, "is_chat_candidate": True, "context_length": None},
        ]
        with patch.object(config, "USE_LOCAL_OLLAMA", True), \
             patch.object(config, "OLLAMA_BASE_URL", "http://localhost:11434/v1"), \
             patch.object(config, "OLLAMA_MODEL", "qwen2.5-coder:7b"), \
             patch("settings.models_router.fetch_connected_models", AsyncMock(return_value=(ollama_models, None))):

            # Active config + get_llm must switch to Ollama
            client = get_llm()
            assert client.model_name == "qwen2.5-coder:7b"
            assert "11434" in str(client.openai_api_base)

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                res = await ac.get("/api/settings/models")
                assert res.status_code == 200
                data = res.json()
                assert data["mode"] == "ollama"
                assert data["default_model"] == "qwen2.5-coder:7b"
                assert all(m["owned_by"] == "ollama" for m in data["models"])
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        _USER_LOCKED_MODELS.pop(uid, None)


@pytest.mark.asyncio
async def test_fetch_connected_models_handles_null_data():
    """Ollama returns {'object':'list','data':null} when no models are pulled yet; verify no crash."""
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {"object": "list", "data": None}

    fake_client = AsyncMock()
    fake_client.get = AsyncMock(return_value=fake_resp)
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=False)

    with patch("settings.models_router.httpx.AsyncClient", return_value=fake_client):
        models, err = await fetch_connected_models("http://localhost:11434/v1", "ollama")
        assert models == []
        assert err is None
