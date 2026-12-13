"""
Web Source Connectors & Parsers.
Provides async source fetchers (Bing Web RSS, Bing/Google News RSS, Wikipedia API,
StackExchange API, DDG Instant) and RSS normalization helpers.
"""
import html
import logging
import re
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Dict, List

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

BING_WEB_RSS_URL = "https://www.bing.com/search"
BING_NEWS_RSS_URL = "https://www.bing.com/news/search"
GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search"
STACKEXCHANGE_SEARCH_URL = "https://api.stackexchange.com/2.3/search/advanced"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
DDG_INSTANT_URL = "https://api.duckduckgo.com/"

GENERIC_TITLES = {"latest news", "india news", "news", "top news", "breaking news", "world news", "home"}
BOILERPLATE_SNIPPETS = (
    "get all the latest news",
    "brings the latest news headlines",
    "find latest world news",
    "complete coverage on the latest",
)


def is_technical_query(query: str) -> bool:
    """Return True when a query targets programming languages, libraries, or tracebacks."""
    return bool(re.search(
        r"\b(python|error|exception|traceback|library|pip|api|json|regex|code|bug|sql|fastapi|async|pydantic|documentation)\b",
        query or "",
        re.IGNORECASE,
    ))


def _unwrap_bing_url(raw_link: str) -> str:
    if not raw_link:
        return ""
    parsed = urllib.parse.urlsplit(raw_link)
    if "bing.com" in (parsed.netloc or "").lower() and "apiclick" in parsed.path.lower():
        target = urllib.parse.parse_qs(parsed.query).get("url", [""])[0]
        if target.startswith(("http://", "https://")):
            return target
    return raw_link


def normalize_title_key(title: str) -> str:
    clean = re.sub(r"\s+-\s+[^-]+$", "", title or "").strip().lower()
    return re.sub(r"[^a-z0-9]+", " ", clean).strip()


def _parse_pub_ts(pub_date: str) -> float:
    if not pub_date:
        return 0.0
    try:
        return parsedate_to_datetime(pub_date).timestamp()
    except Exception:
        return 0.0


def parse_rss_items(xml_text: str, default_source: str = "Web") -> List[Dict[str, str]]:
    """Parse Bing Web/News or Google News RSS XML into normalized search records."""
    items: List[Dict[str, str]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for el in root.findall(".//item"):
        raw_title = html.unescape((el.findtext("title") or "").strip())
        low_t = raw_title.lower()
        if not raw_title or low_t in GENERIC_TITLES or low_t.startswith("latest news,") or "videos & photos" in low_t:
            continue

        raw_desc = el.findtext("description") or ""
        desc_text = html.unescape(BeautifulSoup(raw_desc, "html.parser").get_text(" ", strip=True)).strip()
        if any(b in desc_text.lower() for b in BOILERPLATE_SNIPPETS):
            continue

        raw_link = _unwrap_bing_url((el.findtext("link") or "").strip())
        if not raw_link.startswith(("http://", "https://")):
            continue
        if any(seg in raw_link.lower() for seg in ("/topics/", "/tag/", "/topic/", "/city/")):
            continue

        src_el = el.find("source")
        if src_el is None:
            src_el = next((c for c in el if c.tag.lower().endswith("}source") or c.tag.lower() == "source"), None)
        source = html.unescape((src_el.text or "").strip()) if src_el is not None and src_el.text else ""
        if not source and " - " in raw_title:
            source = raw_title.rsplit(" - ", 1)[-1].strip()
        title = raw_title[: -len(f" - {source}")].strip() if source and raw_title.endswith(f" - {source}") else raw_title

        summary = desc_text
        if not summary or (summary.lower().startswith(title.lower()[:40]) and len(summary) <= len(title) + len(source) + 12):
            summary = ""

        pub_date = (el.findtext("pubDate") or "").strip()
        domain = urllib.parse.urlsplit(raw_link).netloc.replace("www.", "")
        items.append({
            "title": title,
            "summary": summary,
            "snippet": summary or title,
            "source": source or domain or default_source,
            "published_at": pub_date or "Web",
            "url": raw_link,
            "_ts": _parse_pub_ts(pub_date),
        })
    return items


async def fetch_rss(client: httpx.AsyncClient, url: str, params: dict, origin: str) -> List[Dict[str, str]]:
    try:
        resp = await client.get(url, params=params)
        if resp.status_code == 200 and "<item>" in resp.text:
            return parse_rss_items(resp.text, default_source=origin)
    except Exception as exc:
        logger.debug("RSS search failed (%s): %s", origin, exc)
    return []


async def search_wikipedia(client: httpx.AsyncClient, query: str, limit: int = 2) -> List[Dict[str, str]]:
    try:
        clean_q = re.sub(r"\b(python|library|example|documentation|fix|latest)\b", "", query, flags=re.I).strip() or query
        resp = await client.get(
            WIKIPEDIA_API_URL,
            params={"action": "query", "list": "search", "srsearch": clean_q[:120], "srlimit": limit, "format": "json"},
        )
        if resp.status_code != 200:
            return []
        out: List[Dict[str, str]] = []
        for item in ((resp.json().get("query") or {}).get("search") or [])[:limit]:
            title = (item.get("title") or "").strip()
            snippet = html.unescape(BeautifulSoup(item.get("snippet", ""), "html.parser").get_text(" ", strip=True))
            if title:
                slug = urllib.parse.quote(title.replace(" ", "_"))
                out.append({
                    "title": f"{title} - Wikipedia",
                    "summary": snippet,
                    "snippet": snippet,
                    "source": "Wikipedia",
                    "published_at": "Reference",
                    "url": f"https://en.wikipedia.org/wiki/{slug}",
                    "_ts": 0.0,
                })
        return out
    except Exception:
        return []


async def search_stackexchange(client: httpx.AsyncClient, query: str, limit: int = 3) -> List[Dict[str, str]]:
    try:
        resp = await client.get(
            STACKEXCHANGE_SEARCH_URL,
            params={"order": "desc", "sort": "relevance", "q": query[:140], "site": "stackoverflow", "pagesize": limit},
        )
        if resp.status_code != 200:
            return []
        out: List[Dict[str, str]] = []
        for item in (resp.json().get("items") or [])[:limit]:
            title = html.unescape(item.get("title", "")).strip()
            link = item.get("link", "")
            tags = ", ".join(item.get("tags") or [])
            if title and link:
                snip = f"StackOverflow Q&A (tags: {tags}; score: {item.get('score', 0)})."
                out.append({"title": title, "summary": snip, "snippet": snip, "source": "StackOverflow", "published_at": "Reference", "url": link, "_ts": 0.0})
        return out
    except Exception:
        return []


async def search_ddg_instant(client: httpx.AsyncClient, query: str) -> List[Dict[str, str]]:
    try:
        resp = await client.get(DDG_INSTANT_URL, params={"q": query[:140], "format": "json", "no_html": "1", "skip_disambig": "1"})
        if resp.status_code != 200:
            return []
        data = resp.json()
        abstract = (data.get("AbstractText") or "").strip()
        url = (data.get("AbstractURL") or "").strip()
        if abstract and url:
            return [{"title": (data.get("Heading") or query).strip(), "summary": abstract, "snippet": abstract, "source": "Instant Answer", "published_at": "Reference", "url": url, "_ts": 0.0}]
    except Exception:
        pass
    return []
