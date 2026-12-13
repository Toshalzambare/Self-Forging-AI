"""
Document Text Extraction Service.
Extracts clean, readable text from PDFs, Markdown, Text, CSV, JSON, and source code files.
"""

import io
import json
import logging
from storage.office_extractors import (
    extract_legacy_office_strings,
    extract_text_from_docx,
    extract_text_from_odf,
    extract_text_from_pptx,
    extract_text_from_rtf,
    extract_text_from_xlsx,
    extract_text_from_zip,
)

logger = logging.getLogger(__name__)

# Maximum characters extracted into context to prevent memory/token overflows
MAX_EXTRACTED_CHARS = 100_000


def extract_text_from_pdf(content: bytes) -> str:
    """Extract readable text from PDF bytes using pypdf."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return "[Error: PDF is encrypted and requires a password]"

        extracted_pages = []
        for idx, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            if page_text.strip():
                extracted_pages.append(f"--- Page {idx + 1} ---\n{page_text.strip()}")

        if not extracted_pages:
            return "[Notice: PDF contains no extractable text or consists solely of scanned images]"

        combined = "\n\n".join(extracted_pages)
        if len(combined) > MAX_EXTRACTED_CHARS:
            return combined[:MAX_EXTRACTED_CHARS] + f"\n\n... [Truncated: exceeded {MAX_EXTRACTED_CHARS} chars]"
        return combined
    except Exception as exc:
        logger.warning("Failed extracting text from PDF: %s", str(exc))
        return f"[Error extracting PDF text: {str(exc)}]"


def extract_text_from_document(filename: str, content: bytes, content_type: str = "") -> str:
    """
    Main extraction dispatcher supporting PDF, Excel, Word, PowerPoint,
    OpenDocument, RTF, ZIP, JSON, CSV/TSV, Markdown, HTML, code, and arbitrary files.
    """
    lower_name = (filename or "").lower()
    lower_type = (content_type or "").lower()

    if lower_name.endswith(".pdf") or "application/pdf" in lower_type:
        text = extract_text_from_pdf(content)
    elif lower_name.endswith((".xlsx", ".xlsm")) or "spreadsheetml.sheet" in lower_type:
        text = extract_text_from_xlsx(content)
    elif lower_name.endswith((".docx", ".docm")) or "wordprocessingml.document" in lower_type:
        text = extract_text_from_docx(content)
    elif lower_name.endswith((".pptx", ".pptm")) or "presentationml.presentation" in lower_type:
        text = extract_text_from_pptx(content)
    elif lower_name.endswith((".odt", ".ods", ".odp")):
        text = extract_text_from_odf(content)
    elif lower_name.endswith(".rtf") or "rtf" in lower_type:
        text = extract_text_from_rtf(content)
    elif lower_name.endswith((".doc", ".xls", ".ppt")):
        text = extract_legacy_office_strings(content, filename)
    elif lower_name.endswith(".zip") or "zip" in lower_type:
        text = extract_text_from_zip(content)
    elif lower_name.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".mp3", ".mp4", ".wav", ".exe", ".bin", ".dll")) or lower_type.startswith(("image/", "audio/", "video/")):
        return f"[Binary attachment: {filename} ({len(content)} bytes, {content_type or 'binary'})]"
    else:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            if b"\x00" in content[:4096]:
                return f"[Binary attachment: {filename} ({len(content)} bytes)]"
            try:
                text = content.decode("latin-1")
            except Exception as exc:
                logger.warning("Unable to decode document '%s': %s", filename, str(exc))
                return f"[Binary or unsupported encoding: {filename}]"

    text = text.replace("\x00", "")

    if lower_name.endswith(".json") or "application/json" in lower_type:
        try:
            text = json.dumps(json.loads(text), indent=2)
        except Exception:
            pass

    if len(text) > MAX_EXTRACTED_CHARS:
        return text[:MAX_EXTRACTED_CHARS] + f"\n\n... [Truncated: exceeded {MAX_EXTRACTED_CHARS} chars]"

    return text
