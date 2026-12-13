"""
Universal Internet Research Client.
Coordinates concurrent live searches across general web, encyclopedic, technical Q&A,
and timely news feeds, deduplicates results, and reads top public pages safely.
"""
import asyncio
import re
from typing import Dict, List

import httpx

from agents.research.doc_extractor import extract_documentation
from agents.research.web_sources import (
    BING_NEWS_RSS_URL,
    BING_WEB_RSS_URL,
    GOOGLE_NEWS_RSS_URL,
    fetch_rss,
    is_technical_query,
    normalize_title_key,
    parse_rss_items,
    search_ddg_instant,
    search_stackexchange,
    search_wikipedia,
)
from config import config

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


async def search_internet(
    query: str,
    max_results: int = 10,
    prefer_news: bool = False,
    enrich_pages: bool = False,
    max_page_reads: int = 3,
) -> Dict[str, object]:
    """
    Search the live internet for any topic using Bing Web RSS, Wikipedia,
    timely news RSS (when relevant), and conditional StackExchange for code.
    Optionally extracts deep markdown excerpts from top public result pages.
    """
    clean_q = (query or "").strip()
    if not clean_q:
        return {"results": [], "page_excerpts": []}

    is_india = bool(re.search(r"\b(india|indian|delhi|mumbai|bengaluru|modi|rupee|rbi|isro)\b", clean_q, re.I))
    g_params = (
        {"q": clean_q, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}
        if is_india
        else {"q": clean_q, "hl": "en-US", "gl": "US", "ceid": "US:en"}
    )

    async with httpx.AsyncClient(
        headers={"User-Agent": BROWSER_USER_AGENT},
        timeout=config.SEARCH_TIMEOUT_SECONDS,
        follow_redirects=True,
    ) as client:
        tasks = [
            fetch_rss(client, BING_WEB_RSS_URL, {"q": clean_q, "format": "rss"}, "Bing Web"),
            search_wikipedia(client, clean_q, limit=2),
            search_ddg_instant(client, clean_q),
        ]
        if prefer_news:
            tasks.append(fetch_rss(client, BING_NEWS_RSS_URL, {"q": clean_q, "format": "rss", "qft": 'interval="8"'}, "Bing News"))
            tasks.append(fetch_rss(client, GOOGLE_NEWS_RSS_URL, g_params, "Google News"))
        elif is_technical_query(clean_q):
            tasks.append(search_stackexchange(client, clean_q, limit=min(3, max_results)))

        batches = await asyncio.gather(*tasks, return_exceptions=True)

    all_items: List[Dict[str, str]] = []
    for b in batches:
        if isinstance(b, list):
            all_items.extend(b)

    if prefer_news:
        all_items.sort(key=lambda x: (x.get("_ts", 0.0) + (21600.0 if len(x.get("summary") or "") > 80 else 0.0)), reverse=True)

    merged: List[Dict[str, str]] = []
    seen_urls, seen_titles = set(), set()
    for item in all_items:
        url = item.get("url", "")
        tkey = normalize_title_key(item.get("title", ""))
        if not url or url in seen_urls or (tkey and tkey in seen_titles):
            continue
        seen_urls.add(url)
        if tkey:
            seen_titles.add(tkey)
        item.pop("_ts", None)
        if not item.get("summary"):
            item["summary"] = f"{item['title']} — {item['source']} ({item['published_at']})."
        item["snippet"] = item["summary"]
        merged.append(item)
        if len(merged) >= max_results:
            break

    page_excerpts: List[Dict[str, str]] = []
    if enrich_pages and merged:
        readable = [it for it in merged if "news.google.com" not in it["url"]][:max_page_reads]
        if readable:
            texts = await asyncio.gather(*(extract_documentation(it["url"], timeout=4) for it in readable), return_exceptions=True)
            for it, txt in zip(readable, texts):
                if isinstance(txt, str) and txt.strip():
                    page_excerpts.append({"title": it["title"], "url": it["url"], "content": txt.strip()[:1600]})

    return {"results": merged, "page_excerpts": page_excerpts}


__all__ = ["search_internet", "parse_rss_items", "is_technical_query"]
