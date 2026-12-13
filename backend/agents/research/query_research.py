"""
Query Research & Web Grounding Helper.
Detects prompts needing live internet knowledge across ANY domain (news, companies,
facts, markets, comparisons, specs, history, travel), researches the live web on the
trusted backend host, and reads top public pages cleanly.
"""
import logging
import re
from typing import Dict, List, Tuple

from agents.research.arg_hydrator import hydrate_web_articles_in_args
from config import config
from observability import AgentLifecycleEvent, emit_agent_event

logger = logging.getLogger(__name__)

_WEB_INTENT_RE = re.compile(
    r"\b("
    r"internet|online|web\s*search|search\s+(?:the\s+)?web|search\s+(?:me|for|about)?|"
    r"google|browse|look\s*up|research\s+(?:online|on\s+the\s+web|internet)|"
    r"latest|breaking|today'?s|recent|current(?:ly)?|top\s+\d+\s+.+\b(?:202\d|in\s+the\s+world|india|global)\b|"
    r"headlines|news|nes|current\s+(?:price|rate|weather|score|events)|live\s+(?:score|updates?|news)"
    r")\b",
    re.IGNORECASE,
)

_NEWS_MODE_RE = re.compile(
    r"\b(news|nes|headlines?|breaking|current\s+events|updates?\s+about)\b",
    re.IGNORECASE,
)

_FILLER_PHRASES_RE = re.compile(
    r"\b("
    r"please|kindly|go\s+thr?ough\s+(?:the\s+)?internet|search\s+(?:on\s+|the\s+)?(?:internet|web|online)(?:\s+for)?|"
    r"search\s+(?:me|online|for)|find\s+me|give\s+me|fetch\s+me|get\s+me|research\s+(?:online\s+for|on\s+internet\s+for)?|"
    r"compile|create|generate|with\s+proper\s+de[a-z]*ls|with\s+details|"
    r"in\s+an?\s+(?:word|docx|pdf|excel|csv|markdown|text)\s*(?:file|document|doc|sheet|report)?|"
    r"into\s+an?\s+(?:word|docx|pdf|excel|csv)\s*(?:file|document)?|"
    r"(?:word|docx|pdf|excel|xlsx)\s+(?:file|document|report)|"
    r"\band\b|\bthe\b|\bme\b"
    r")\b",
    re.IGNORECASE,
)


def needs_live_web_search(user_prompt: str) -> bool:
    """Return True when the prompt requests live internet information or current external facts."""
    if not user_prompt or not user_prompt.strip():
        return False
    return bool(_WEB_INTENT_RE.search(user_prompt))


def parse_web_query_intent(user_prompt: str) -> Tuple[str, str, int]:
    """Extract (clean_search_query, mode, desired_count) from natural language prompt."""
    mode = "news" if _NEWS_MODE_RE.search(user_prompt) else "web"
    count_match = re.search(r"\btop\s+(\d{1,2})\b", user_prompt, re.IGNORECASE)
    desired_count = int(count_match.group(1)) if count_match else (10 if mode == "news" else 8)
    desired_count = max(3, min(15, desired_count))

    cleaned = _FILLER_PHRASES_RE.sub(" ", user_prompt)
    cleaned = re.sub(r"\bnes\b", "news", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bdeatils\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[\"'`,.;:]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if len(cleaned) < 4:
        cleaned = user_prompt.strip()[:120]
    elif mode == "news" and "news" not in cleaned.lower():
        cleaned = f"{cleaned} latest news"

    return cleaned, mode, desired_count


async def gather_live_web_context(
    task_prompt: str,
    user_id: str = "",
    session_id: str = "",
) -> Tuple[str, List[Dict[str, str]]]:
    """
    Execute universal host-side internet research when task requires online information.
    Returns (formatted_markdown_context, normalized_web_items).
    """
    if not needs_live_web_search(task_prompt):
        return "", []

    clean_query, mode, desired_count = parse_web_query_intent(task_prompt)
    provider = config.SEARCH_PROVIDER.lower()
    if provider in ("none", "disabled", "off"):
        return "", []

    if provider == "mock":
        from agents.research.search_client import _get_mock_search_results
        raw_items = _get_mock_search_results(clean_query, desired_count)
        excerpts: List[Dict[str, str]] = []
    else:
        from agents.research.internet_research_client import search_internet
        payload = await search_internet(
            query=clean_query,
            max_results=desired_count,
            prefer_news=(mode == "news"),
            enrich_pages=True,
            max_page_reads=3,
        )
        raw_items = list(payload.get("results") or [])
        excerpts = list(payload.get("page_excerpts") or [])

    web_items: List[Dict[str, str]] = []
    for item in raw_items[:desired_count]:
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title or not url:
            continue
        summary = str(item.get("summary") or item.get("snippet") or title).strip()
        web_items.append({
            "title": title,
            "summary": summary,
            "source": str(item.get("source") or "Web Search").strip(),
            "published_at": str(item.get("published_at") or "Web").strip(),
            "url": url,
        })

    if user_id and web_items:
        await emit_agent_event(
            user_id=user_id,
            session_id=session_id,
            event=AgentLifecycleEvent.AGENT_THINKING,
            status="in_progress",
            summary=f"Researched live internet for '{clean_query}' ({len(web_items)} sources, {len(excerpts)} full pages read).",
            data={
                "thought": f"Queried live internet engines for '{clean_query}', retrieved {len(web_items)} sources and extracted {len(excerpts)} detailed pages.",
                "search_query": clean_query,
                "result_count": len(web_items),
                "sources": [x["title"] for x in web_items[:5]],
            },
        )

    if not web_items:
        return "", []

    lines = [
        f"### Live Internet Search Results for '{clean_query}' ({len(web_items)} Verified Online Sources)",
        "Use ONLY these real online facts, sources, and URLs below. Never invent placeholder records:",
    ]
    for idx, item in enumerate(web_items, start=1):
        lines.append(
            f"{idx}. **{item['title']}**\n"
            f"   - Source: {item['source']} | Published: {item['published_at']} | URL: {item['url']}\n"
            f"   - Details: {item['summary']}"
        )

    if excerpts:
        lines.append("\n### Extracted Detailed Web Page Excerpts")
        for ex in excerpts:
            lines.append(f"#### {ex['title']} ({ex['url']})\n{ex['content']}")

    return "\n".join(lines), web_items


async def resolve_task_contexts(
    task_prompt: str,
    doc_ctx: str,
    user_id: str = "",
    session_id: str = "",
) -> Tuple[str, str, List[Dict[str, str]]]:
    """Combine uploaded user document context with live internet research context if needed."""
    web_text, web_items = await gather_live_web_context(task_prompt, user_id=user_id, session_id=session_id)
    parts = [p for p in (doc_ctx, web_text) if p and p.strip()]
    return "\n\n".join(parts), web_text, web_items


__all__ = [
    "needs_live_web_search",
    "parse_web_query_intent",
    "gather_live_web_context",
    "resolve_task_contexts",
    "hydrate_web_articles_in_args",
]
