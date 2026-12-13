"""Tokenization, normalization, and alias helpers for HybridToolSearcher."""
import re
from typing import Set

STOP_WORDS = {
    "a", "an", "the", "in", "on", "at", "to", "for", "of", "and", "or",
    "is", "it", "this", "that", "please", "can", "you", "me", "my", "with",
    "from", "so", "want", "need", "make", "give", "containing", "into",
    "using", "would", "like", "just", "file", "sheet",
}

TOKEN_ALIASES = {
    "excel": "xlsx",
    "spreadsheet": "xlsx",
    "workbook": "xlsx",
    "csv": "csv",
    "mobile": "phone",
}


def tokenize_text(text: str) -> Set[str]:
    """Normalize, stem simple plurals, and tokenize text into non-empty tokens."""
    if not text:
        return set()
    clean = re.sub(r"[^a-zA-Z0-9_]+", " ", text.lower())
    tokens: Set[str] = set()
    for t in clean.split():
        if len(t) <= 1 or t in STOP_WORDS:
            continue
        mapped = TOKEN_ALIASES.get(t, t)
        tokens.add(mapped)
        if len(mapped) >= 4 and mapped.endswith("s") and not mapped.endswith(("ss", "us", "is")):
            tokens.add(mapped[:-1])
    return tokens
