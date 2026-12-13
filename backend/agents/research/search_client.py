"""
Search client for autonomous web research.
Provides unified search interface combining live web sources (DuckDuckGo, StackExchange,
Wikipedia, DuckDuckGo Instant Answer) plus mock provider support for offline testing.
"""
import asyncio
import html
import logging
import re
import urllib.parse
from typing import List, Dict, Optional
import httpx
from bs4 import BeautifulSoup
from config import config

logger = logging.getLogger(__name__)

DUCKDUCKGO_HTML_URL = "https://html.duckduckgo.com/html/"
STACKEXCHANGE_SEARCH_URL = "https://api.stackexchange.com/2.3/search/advanced"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
DDG_INSTANT_URL = "https://api.duckduckgo.com/"


async def _search_duckduckgo(query: str, max_results: int = 3) -> List[Dict[str, str]]:
    """Query DuckDuckGo HTML endpoint directly and extract clean search results."""
    headers = {
        "User-Agent": config.SEARCH_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    async with httpx.AsyncClient(
        headers=headers, timeout=config.SEARCH_TIMEOUT_SECONDS, follow_redirects=True
    ) as client:
        response = await client.post(DUCKDUCKGO_HTML_URL, data={"q": query})
        if response.status_code != 200:
            logger.debug("DuckDuckGo HTML returned status %d; using API fallbacks.", response.status_code)
            return []

        soup = BeautifulSoup(response.text, "html.parser")
        results = []
        for result_div in soup.select(".result"):
            title_elem = result_div.select_one(".result__title a")
            snippet_elem = result_div.select_one(".result__snippet")
            if not title_elem:
                continue
            title = title_elem.get_text(strip=True)
            href = title_elem.get("href", "")
            snippet = snippet_elem.get_text(strip=True) if snippet_elem else ""
            if href.startswith("//"):
                href = "https:" + href
            parsed = urllib.parse.urlsplit(href)
            if parsed.path.startswith("/l/"):
                target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
                if target:
                    href = urllib.parse.unquote(target)
            if href and "duckduckgo.com/y.js" not in href and href.startswith(("http://", "https://")):
                results.append({"title": title, "url": href, "snippet": snippet})
            if len(results) >= max_results:
                break
        return results


async def _search_stackexchange(query: str, max_results: int = 3) -> List[Dict[str, str]]:
    """Query StackOverflow via StackExchange public API for programming/error solutions."""
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": config.SEARCH_USER_AGENT},
            timeout=config.SEARCH_TIMEOUT_SECONDS,
            follow_redirects=True,
        ) as client:
            resp = await client.get(
                STACKEXCHANGE_SEARCH_URL,
                params={"order": "desc", "sort": "relevance", "q": query[:140], "site": "stackoverflow", "pagesize": max_results},
            )
            if resp.status_code != 200:
                return []
            items = resp.json().get("items") or []
            results = []
            for item in items[:max_results]:
                title = html.unescape(item.get("title", "")).strip()
                link = item.get("link", "")
                tags = ", ".join(item.get("tags") or [])
                answered = "Accepted answer available" if item.get("is_answered") else "Community Q&A"
                if title and link:
                    results.append({
                        "title": title,
                        "url": link,
                        "snippet": f"StackOverflow ({answered}; tags: {tags}). Score: {item.get('score', 0)}.",
                    })
            return results
    except Exception as exc:
        logger.debug("StackExchange search failed: %s", exc)
        return []


async def _search_wikipedia(query: str, max_results: int = 2) -> List[Dict[str, str]]:
    """Query Wikipedia Search API for algorithms, math formulas, and domain definitions."""
    try:
        clean_q = re.sub(r"\b(python|library|example|documentation|fix)\b", "", query, flags=re.IGNORECASE).strip() or query
        async with httpx.AsyncClient(
            headers={"User-Agent": config.SEARCH_USER_AGENT},
            timeout=config.SEARCH_TIMEOUT_SECONDS,
            follow_redirects=True,
        ) as client:
            resp = await client.get(
                WIKIPEDIA_API_URL,
                params={"action": "query", "list": "search", "srsearch": clean_q[:120], "srlimit": max_results, "format": "json"},
            )
            if resp.status_code != 200:
                return []
            items = (resp.json().get("query") or {}).get("search") or []
            results = []
            for item in items[:max_results]:
                title = item.get("title", "").strip()
                raw_snippet = BeautifulSoup(item.get("snippet", ""), "html.parser").get_text(" ", strip=True)
                if title:
                    slug = urllib.parse.quote(title.replace(" ", "_"))
                    results.append({
                        "title": f"{title} - Wikipedia",
                        "url": f"https://en.wikipedia.org/wiki/{slug}",
                        "snippet": html.unescape(raw_snippet),
                    })
            return results
    except Exception as exc:
        logger.debug("Wikipedia search failed: %s", exc)
        return []


async def _search_ddg_instant(query: str) -> List[Dict[str, str]]:
    """Query DuckDuckGo Instant Answer JSON API for factual/technical summaries."""
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": config.SEARCH_USER_AGENT},
            timeout=config.SEARCH_TIMEOUT_SECONDS,
            follow_redirects=True,
        ) as client:
            resp = await client.get(DDG_INSTANT_URL, params={"q": query[:140], "format": "json", "no_html": "1", "skip_disambig": "1"})
            if resp.status_code != 200:
                return []
            data = resp.json()
            abstract = (data.get("AbstractText") or "").strip()
            url = (data.get("AbstractURL") or "").strip()
            heading = (data.get("Heading") or query).strip()
            if abstract and url:
                return [{"title": heading, "url": url, "snippet": abstract}]
            return []
    except Exception:
        return []


async def _search_live(query: str, max_results: int) -> List[Dict[str, str]]:
    """Query DuckDuckGo and reliable public technical APIs concurrently."""
    ddg_res, so_res, wiki_res, ia_res = await asyncio.gather(
        _search_duckduckgo(query, max_results),
        _search_stackexchange(query, max_results),
        _search_wikipedia(query, max(1, max_results - 1)),
        _search_ddg_instant(query),
        return_exceptions=True,
    )
    merged: List[Dict[str, str]] = []
    seen_urls = set()
    for batch in (ddg_res, so_res, ia_res, wiki_res):
        if isinstance(batch, list):
            for item in batch:
                url = item.get("url", "")
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    merged.append(item)
                if len(merged) >= max_results:
                    return merged
    return merged


def _get_mock_search_results(query: str, max_results: int = 3) -> List[Dict[str, str]]:
    """Return deterministic mock search results for unit testing and offline environments."""
    results = [
        {
            "title": f"Mock Documentation: {query} (Part 1)",
            "url": "https://docs.python.org/3/library/mock.html",
            "snippet": f"Official documentation and examples for implementing {query} using standard library.",
        },
        {
            "title": f"Mock Guide: {query} (Part 2)",
            "url": "https://pypi.org/project/mock-guide/",
            "snippet": f"Community guidelines and best practices for {query}.",
        },
        {
            "title": f"Mock Reference: {query} (Part 3)",
            "url": "https://github.com/example/mock-repo",
            "snippet": f"Reference implementation and error solutions for {query}.",
        },
    ]
    return results[:max_results]


async def search_web(query: str, max_results: Optional[int] = None) -> List[Dict[str, str]]:
    """
    Search the internet for technical documentation and return structured results.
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
        return await _search_live(query.strip(), limit)
    except Exception as e:
        logger.warning("Web search failed for query '%s': %s", query, str(e))
        return []
