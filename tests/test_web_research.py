"""
Unit test suite for the Autonomous Web Research Engine (Plan 04-02).
Tests:
- Search client querying with mock and DuckDuckGo fallbacks
- HTML cleaning and documentation extraction
- ResearchEngine core error extraction, capability grounding, and error resolution
- Forge and Repair nodes augmented with autonomous web research
"""
import pytest
import os
import sys
from unittest.mock import patch, AsyncMock, MagicMock

# Add backend directory to sys.path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from config import config
from agents.research.search_client import search_web, _get_mock_search_results
from agents.research.doc_extractor import clean_html_to_markdown, extract_documentation
from agents.research.engine import ResearchEngine
from agents.nodes.forge import forge_node
from agents.nodes.repair import repair_node
from langchain_core.messages import AIMessage


@pytest.mark.asyncio
async def test_search_web_empty_query():
    """Verify search_web safely returns empty list on blank or whitespace query."""
    res = await search_web("")
    assert res == []
    res_ws = await search_web("   ")
    assert res_ws == []


@pytest.mark.asyncio
async def test_search_web_mock_provider():
    """Verify search_web with mock provider returns structured mock data adhering to limit."""
    original_provider = config.SEARCH_PROVIDER
    try:
        config.SEARCH_PROVIDER = "mock"
        results = await search_web("python json validation", max_results=2)
        assert len(results) == 2
        for r in results:
            assert "title" in r
            assert "url" in r
            assert "snippet" in r
            assert "python json validation" in r["title"]
    finally:
        config.SEARCH_PROVIDER = original_provider


def test_clean_html_to_markdown_basic_and_filtering():
    """Verify scripts, styles, navigation, and boilerplate tags are removed and technical text preserved."""
    html = """
    <html>
        <head><title>Test Documentation</title></head>
        <nav><a href="/home">Home</a></nav>
        <script>console.log('noise');</script>
        <style>body { color: red; }</style>
        <main>
            <h1>FastAPI Tutorial</h1>
            <p>FastAPI is a modern, fast web framework.</p>
            <pre>from fastapi import FastAPI
app = FastAPI()</pre>
            <ul>
                <li>High performance</li>
                <li>Easy to learn</li>
            </ul>
        </main>
        <footer>Copyright 2026</footer>
    </html>
    """
    md = clean_html_to_markdown(html)
    assert "FastAPI Tutorial" in md
    assert "FastAPI is a modern, fast web framework." in md
    assert "```python" in md
    assert "from fastapi import FastAPI" in md
    assert "High performance" in md
    # Stripped tags
    assert "console.log" not in md
    assert "color: red" not in md
    assert "Copyright 2026" not in md


def test_clean_html_to_markdown_empty_and_truncation():
    """Verify empty input and truncation at max_chars limit."""
    assert clean_html_to_markdown("") == ""

    long_html = "<div>" + "<p>Extremely long documentation text paragraph.</p>" * 200 + "</div>"
    result = clean_html_to_markdown(long_html, max_chars=300)
    assert len(result) <= 350
    assert "... [documentation truncated]" in result


@pytest.mark.asyncio
async def test_extract_documentation_invalid_url():
    """Verify invalid or non-HTTP URLs return an empty string safely."""
    assert await extract_documentation("") == ""
    assert await extract_documentation("not_a_url") == ""
    assert await extract_documentation("ftp://example.com") == ""


def test_research_engine_extract_core_error():
    """Verify regex extraction of python exceptions from tracebacks."""
    assert ResearchEngine._extract_core_error("") == ""

    traceback_1 = """
Traceback (most recent call last):
  File "test_tool.py", line 12, in <module>
    res = execute(0)
  File "tool.py", line 4, in execute
    return 100 / divisor
ZeroDivisionError: division by zero
    """
    assert ResearchEngine._extract_core_error(traceback_1) == "ZeroDivisionError: division by zero"

    traceback_2 = """
Traceback (most recent call last):
  File "sandbox.py", line 40, in run
KeyError: 'missing_key'
    """
    assert ResearchEngine._extract_core_error(traceback_2) == "KeyError: 'missing_key'"

    fallback_text = "Custom failure occurred during execution"
    assert ResearchEngine._extract_core_error(fallback_text) == fallback_text


@pytest.mark.asyncio
async def test_research_capability_formatting():
    """Verify research_capability queries web and formats markdown reference."""
    original_provider = config.SEARCH_PROVIDER
    try:
        config.SEARCH_PROVIDER = "mock"
        doc = await ResearchEngine.research_capability("calculate prime numbers")
        assert "Verified External Documentation Reference" in doc
        assert "Mock Documentation: python calculate prime numbers documentation library example" in doc
    finally:
        config.SEARCH_PROVIDER = original_provider


@pytest.mark.asyncio
async def test_research_error_formatting():
    """Verify research_error extracts exception and formats remediation context."""
    original_provider = config.SEARCH_PROVIDER
    try:
        config.SEARCH_PROVIDER = "mock"
        guidance = await ResearchEngine.research_error(
            "TypeError: unsupported operand type(s) for +: 'int' and 'str'"
        )
        assert "Verified Error Resolution Guidance" in guidance
        assert "TypeError: unsupported operand type(s) for +: 'int' and 'str'" in guidance
    finally:
        config.SEARCH_PROVIDER = original_provider


@pytest.mark.asyncio
async def test_forge_node_autonomously_researches_documentation():
    """Verify forge_node triggers web research when documentation_context is empty."""
    original_provider = config.SEARCH_PROVIDER
    try:
        config.SEARCH_PROVIDER = "mock"
        initial_state = {
            "missing_capability": "parse bibtex citations",
            "documentation_context": "",
        }

        mock_llm_response = AIMessage(
            content='```json\n{"python_code": "def execute(): pass", "json_schema": {"type": "object"}}\n```'
        )

        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=mock_llm_response)

        with patch("agents.nodes.forge.llm", mock_llm):
            result = await forge_node(initial_state)

            assert "generated_code" in result
            assert "documentation_context" in result
            assert "Verified External Documentation Reference" in result["documentation_context"]
            assert result["repair_attempts"] == 0

            # Verify prompt received documentation context
            call_args = mock_llm.ainvoke.call_args[0][0]
            human_msg = call_args[1].content
            assert "parse bibtex citations" in human_msg
            assert "Verified External Documentation Reference" in human_msg
    finally:
        config.SEARCH_PROVIDER = original_provider


@pytest.mark.asyncio
async def test_repair_node_autonomously_researches_error():
    """Verify repair_node triggers web research when sandbox errors are present."""
    original_provider = config.SEARCH_PROVIDER
    try:
        config.SEARCH_PROVIDER = "mock"
        initial_state = {
            "generated_code": "def execute(x): return 10 / x",
            "sandbox_results": "ZeroDivisionError: division by zero",
            "repair_attempts": 0,
        }

        mock_llm_response = AIMessage(
            content='```json\n{"python_code": "def execute(x): return 10 / x if x != 0 else 0"}\n```'
        )

        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=mock_llm_response)

        with patch("agents.nodes.repair.llm", mock_llm):
            result = await repair_node(initial_state)

            assert "generated_code" in result
            assert "documentation_context" in result
            assert "Verified Error Resolution Guidance" in result["documentation_context"]
            assert result["repair_attempts"] == 1

            # Verify prompt received the error resolution guidance
            call_args = mock_llm.ainvoke.call_args[0][0]
            human_msg = call_args[1].content
            assert "ZeroDivisionError: division by zero" in human_msg
            assert "Verified Error Resolution Guidance" in human_msg
    finally:
        config.SEARCH_PROVIDER = original_provider


def test_is_safe_url_ssrf_protection():
    """Verify is_safe_url blocks loopback, private, and internal addresses."""
    from agents.research.doc_extractor import is_safe_url

    assert is_safe_url("http://localhost") is False
    assert is_safe_url("http://127.0.0.1:8000/doc") is False
    assert is_safe_url("http://169.254.169.254/latest/meta-data") is False
    assert is_safe_url("http://192.168.1.1/admin") is False
    assert is_safe_url("http://10.0.0.1/internal") is False
    assert is_safe_url("http://[::1]/") is False
    assert is_safe_url("ftp://example.com") is False
    # Valid public domain
    assert is_safe_url("https://docs.python.org/3/") is True


def test_parse_rss_items_bing_unwrap_and_dedup():
    """Verify universal RSS parser extracts titles, decodes Bing wrapper URLs, strips HTML, and filters generic titles."""
    from agents.research.internet_research_client import parse_rss_items, is_technical_query

    assert is_technical_query("latest news about India") is False
    assert is_technical_query("python fastapi json validation error") is True

    rss_xml = """<?xml version="1.0" encoding="utf-8"?>
    <rss version="2.0"><channel>
        <item>
            <title>Latest News</title>
            <link>https://example.com/latest</link>
            <description>Generic hub</description>
        </item>
        <item>
            <title>India-Canada sign trade framework - The Hindu</title>
            <link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fwww.thehindu.com%2fnews%2ftrade-deal</link>
            <description>&lt;p&gt;Both nations announced expanded bilateral tariff reductions across technology and clean energy sectors.&lt;/p&gt;</description>
            <pubDate>Sun, 13 Dec 2026 12:00:00 GMT</pubDate>
            <source>The Hindu</source>
        </item>
    </channel></rss>"""
    items = parse_rss_items(rss_xml, "Bing News")
    assert len(items) == 1
    assert items[0]["title"] == "India-Canada sign trade framework"
    assert items[0]["source"] == "The Hindu"
    assert items[0]["url"] == "https://www.thehindu.com/news/trade-deal"
    assert "expanded bilateral tariff reductions" in items[0]["summary"]


def test_web_intent_detection_and_article_hydration():
    """Verify live web search intent detection across general & news topics and deterministic hydration."""
    from agents.research.query_research import (
        needs_live_web_search,
        parse_web_query_intent,
        hydrate_web_articles_in_args,
    )

    news_prompt = "go though internet and search me the latest news about india and give me top 10 nes with proper deatils in an word file"
    general_prompt = "search online for top 10 startups in India 2026 with valuations"
    assert needs_live_web_search(news_prompt) is True
    assert needs_live_web_search(general_prompt) is True
    assert needs_live_web_search("calculate fibonacci sequence up to 20") is False

    clean_q, mode, count = parse_web_query_intent(news_prompt)
    assert mode == "news"
    assert count == 10
    assert "india" in clean_q.lower()

    gen_q, gen_mode, gen_count = parse_web_query_intent(general_prompt)
    assert gen_mode == "web"
    assert gen_count == 10
    assert "startups" in gen_q.lower()

    schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "top_n": {"type": "integer"},
            "articles": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}, "summary": {"type": "string"}, "url": {"type": "string"}},
                },
            },
        },
    }
    web_items = [
        {"title": f"Real Headline {i}", "summary": f"Real summary {i}", "source": "The Hindu", "published_at": "2026-12-13", "url": f"https://thehindu.com/{i}"}
        for i in range(1, 11)
    ]
    # Should replace empty/missing or dummy placeholder lists with live web_items
    args_empty = {"query": "India", "top_n": 10}
    hydrated = hydrate_web_articles_in_args(args_empty, schema, web_items)
    assert len(hydrated["articles"]) == 10
    assert hydrated["articles"][0]["url"] == "https://thehindu.com/1"

    args_dummy = {
        "query": "India",
        "top_n": 5,
        "articles": [{"title": "India News Update #1", "source": "In-Memory News Feed", "url": "https://example.com/news/1"}],
    }
    hydrated_dummy = hydrate_web_articles_in_args(args_dummy, schema, web_items)
    assert len(hydrated_dummy["articles"]) == 5
    assert hydrated_dummy["articles"][0]["source"] == "The Hindu"


@pytest.mark.asyncio
async def test_core_node_injects_live_web_context_into_forge_state():
    """Verify core_node fetches live web results when prompt needs internet and propagates web_results to forge."""
    from agents.nodes.core import core_node
    from langchain_core.messages import HumanMessage

    original_provider = config.SEARCH_PROVIDER
    try:
        config.SEARCH_PROVIDER = "mock"
        mock_llm_response = AIMessage(
            content='{"is_tool_needed": true, "missing_capability_description": "News docx generator", "response_to_user": "Forging tool"}'
        )
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=mock_llm_response)

        state = {
            "messages": [HumanMessage(content="go through internet and search latest news about India top 5 in word file")],
            "task": "go through internet and search latest news about India top 5 in word file",
            "user_id": "",
            "session_id": "test-web-ctx",
            "document_context": "",
        }
        with patch("agents.nodes.core.llm", mock_llm):
            out = await core_node(state)

        assert out.get("missing_capability") == "News docx generator"
        assert "Live Internet Search Results" in (out.get("document_context") or "")
        assert len(out.get("web_results") or []) == 5
        human_prompt_sent = mock_llm.ainvoke.call_args[0][0][1].content
        assert "Mock Documentation:" in human_prompt_sent
    finally:
        config.SEARCH_PROVIDER = original_provider


