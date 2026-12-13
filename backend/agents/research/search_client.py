"""
Search client facade for autonomous web & internet research.
Routes live queries through the universal internet_research_client and supports
deterministic mock results for offline unit tests.
"""
import logging
from typing import Dict, List, Optional

from config import config

logger = logging.getLogger(__name__)


def _get_mock_search_results(query: str, max_results: int = 3) -> List[Dict[str, str]]:
    """Return deterministic mock search results for unit testing and offline environments."""
    q = (query or "").strip()
    return [
        {
            "title": f"Mock Documentation: {q} (Part {i})",
            "url": (
                "https://docs.python.org/3/library/mock.html"
                if i == 1
                else f"https://pypi.org/project/mock-guide-{i}/"
            ),
            "snippet": f"Verified reference details and examples for {q} (item {i}).",
            "summary": f"Verified reference details and examples for {q} (item {i}).",
            "source": "Mock Web Search",
            "published_at": "2026-12-13",
        }
        for i in range(1, max_results + 1)
    ]


async def search_web(
    query: str,
    max_results: Optional[int] = None,
    mode: str = "auto",
) -> List[Dict[str, str]]:
    """
    Search the internet and return structured results.
    Never raises exceptions; logs warnings and returns an empty list on failure.
    """
    if not query or not query.strip():
        return []

    limit = max_results or config.SEARCH_MAX_RESULTS
    provider = config.SEARCH_PROVIDER.lower()

    if provider in ("none", "disabled", "off"):
        return []

    if provider == "mock":
        return _get_mock_search_results(query.strip(), limit)

    try:
        from agents.research.internet_research_client import search_internet
        payload = await search_internet(
            query=query.strip(),
            max_results=limit,
            prefer_news=(mode == "news"),
            enrich_pages=False,
        )
        return list(payload.get("results") or [])
    except Exception as e:
        logger.warning("Web search failed for query '%s': %s", query, str(e))
        return []
