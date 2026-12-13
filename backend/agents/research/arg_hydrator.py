"""
Argument Hydration Helper for Live Web Search Results.
Deterministically populates compatible array parameters in tool arguments
from live fetched web items without overwriting custom domain schemas.
"""
from typing import Any, Dict, List, Optional

_ARRAY_PARAM_PRIORITY = (
    "articles",
    "news_items",
    "news",
    "stories",
    "results",
    "sources",
    "links",
    "items",
    "records",
    "entries",
)

_SEARCH_RESULT_KEYS = {
    "title", "headline", "url", "link", "source",
    "summary", "description", "published_at", "date", "snippet",
}


def _adapt_item_for_schema(item: Dict[str, str], item_props: Dict[str, Any]) -> Dict[str, str]:
    if not isinstance(item_props, dict) or not item_props:
        return dict(item)
    adapted = dict(item)
    if "description" in item_props and "description" not in adapted:
        adapted["description"] = item["summary"]
    if "details" in item_props and "details" not in adapted:
        adapted["details"] = item["summary"]
    if "link" in item_props and "link" not in adapted:
        adapted["link"] = item["url"]
    if "date" in item_props and "date" not in adapted:
        adapted["date"] = item["published_at"]
    return adapted


def _is_placeholder_list(val: Any) -> bool:
    if not isinstance(val, list) or len(val) == 0:
        return True
    first = val[0]
    if isinstance(first, dict):
        blob = " ".join(str(v) for v in first.values()).lower()
        return "example.com" in blob or "in-memory" in blob or "update #1" in blob
    return False


def _is_search_item_compatible(item_props: Dict[str, Any]) -> bool:
    if not isinstance(item_props, dict) or not item_props:
        return True
    keys = {k.lower() for k in item_props.keys()}
    return bool(keys & _SEARCH_RESULT_KEYS)


def hydrate_web_articles_in_args(
    args: Optional[Dict[str, Any]],
    schema: Optional[Dict[str, Any]],
    web_items: Optional[List[Dict[str, str]]],
) -> Dict[str, Any]:
    """Populate article/search-result array parameters from live web items when missing or mock."""
    hydrated = dict(args) if isinstance(args, dict) else {}
    if not web_items or not isinstance(schema, dict):
        return hydrated

    props = schema.get("properties")
    if not isinstance(props, dict) or not props:
        return hydrated

    target_prop: Optional[str] = None
    for candidate in _ARRAY_PARAM_PRIORITY:
        p_def = props.get(candidate)
        if isinstance(p_def, dict):
            p_type = p_def.get("type")
            if p_type == "array" or (isinstance(p_type, list) and "array" in p_type):
                item_props = ((p_def.get("items") or {}).get("properties")) or {}
                if _is_search_item_compatible(item_props):
                    target_prop = candidate
                    break

    if not target_prop:
        return hydrated

    existing = hydrated.get(target_prop)
    desired_n: Optional[int] = None
    for count_key in ("top_n", "limit", "count", "max_items", "num_articles"):
        raw_n = hydrated.get(count_key)
        if isinstance(raw_n, int) and raw_n > 0:
            desired_n = raw_n
            break

    should_replace = _is_placeholder_list(existing) or (
        isinstance(existing, list)
        and len(existing) < min(len(web_items), desired_n or len(web_items))
    )
    if should_replace:
        item_props = ((props[target_prop].get("items") or {}).get("properties")) or {}
        slice_limit = desired_n if desired_n else len(web_items)
        hydrated[target_prop] = [_adapt_item_for_schema(it, item_props) for it in web_items[:slice_limit]]

    return hydrated
