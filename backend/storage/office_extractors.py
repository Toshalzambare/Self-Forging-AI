"""
Stdlib Extractors for Office, OpenDocument, RTF, Archive, and Legacy Office Files.
Zero third-party dependencies: uses zipfile, xml.etree.ElementTree, and regex safely.
"""
import io
import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import List

logger = logging.getLogger(__name__)
MAX_OFFICE_CHARS = 100_000


def extract_text_from_xlsx(content: bytes) -> str:
    """Extract readable spreadsheet rows from .xlsx/.xlsm using stdlib zipfile + ET."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            shared: List[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.iter():
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(t.text or "" for t in si.iter() if (t.tag.endswith("}t") or t.tag == "t")))

            sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not sheets:
                return "[Empty Excel workbook]"

            out_blocks: List[str] = []
            for sname in sheets:
                root = ET.fromstring(zf.read(sname))
                rows_text: List[str] = []
                for row in root.iter():
                    if not (row.tag.endswith("}row") or row.tag == "row"):
                        continue
                    cells: List[str] = []
                    for c in row:
                        if not (c.tag.endswith("}c") or c.tag == "c"):
                            continue
                        ctype = c.attrib.get("t", "")
                        val = ""
                        if ctype == "inlineStr":
                            val = "".join(t.text or "" for t in c.iter() if (t.tag.endswith("}t") or t.tag == "t"))
                        else:
                            v_elem = next((ch for ch in c if ch.tag.endswith("}v") or ch.tag == "v"), None)
                            if v_elem is not None and v_elem.text is not None:
                                if ctype == "s" and v_elem.text.isdigit() and int(v_elem.text) < len(shared):
                                    val = shared[int(v_elem.text)]
                                else:
                                    val = v_elem.text
                        cells.append(val)
                    if any(cell.strip() for cell in cells):
                        rows_text.append("\t".join(cells))
                if rows_text:
                    out_blocks.append(f"--- {sname.rsplit('/', 1)[-1]} ---\n" + "\n".join(rows_text))

            return ("\n\n".join(out_blocks) or "[Empty Excel worksheet]")[:MAX_OFFICE_CHARS]
    except Exception as exc:
        logger.warning("Failed extracting XLSX: %s", exc)
        return "[Spreadsheet attachment; could not parse XLSX XML]"


def extract_text_from_docx(content: bytes) -> str:
    """Extract paragraphs and tables from Word .docx/.docm archives."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            if "word/document.xml" not in zf.namelist():
                return "[Empty Word document]"
            root = ET.fromstring(zf.read("word/document.xml"))
            paragraphs: List[str] = []
            for elem in root.iter():
                if elem.tag.endswith("}p") or elem.tag == "p":
                    txt = "".join(t.text or "" for t in elem.iter() if (t.tag.endswith("}t") or t.tag == "t"))
                    if txt.strip():
                        paragraphs.append(txt.strip())
            return ("\n".join(paragraphs) or "[Empty Word document]")[:MAX_OFFICE_CHARS]
    except Exception as exc:
        logger.warning("Failed extracting DOCX: %s", exc)
        return "[Word attachment; could not parse DOCX XML]"


def _slide_sort_key(name: str) -> int:
    m = re.search(r"(\d+)\.xml$", name)
    return int(m.group(1)) if m else 9999


def extract_text_from_pptx(content: bytes) -> str:
    """Extract slide text and speaker notes from PowerPoint .pptx/.pptm archives."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            slides = sorted(
                (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                key=_slide_sort_key,
            )
            if not slides:
                return "[Empty PowerPoint presentation]"
            blocks: List[str] = []
            for idx, sname in enumerate(slides, 1):
                root = ET.fromstring(zf.read(sname))
                texts = [t.text.strip() for t in root.iter() if (t.tag.endswith("}t") or t.tag == "t") and t.text and t.text.strip()]
                if texts:
                    blocks.append(f"--- Slide {idx} ---\n" + "\n".join(texts))
            return ("\n\n".join(blocks) or "[Empty PowerPoint slides]")[:MAX_OFFICE_CHARS]
    except Exception as exc:
        logger.warning("Failed extracting PPTX: %s", exc)
        return "[PowerPoint attachment; could not parse PPTX XML]"


def extract_text_from_odf(content: bytes) -> str:
    """Extract text from OpenDocument (.odt, .ods, .odp) content.xml."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            if "content.xml" not in zf.namelist():
                return "[Empty OpenDocument file]"
            root = ET.fromstring(zf.read("content.xml"))
            lines = ["".join(el.itertext()).strip() for el in root.iter() if el.tag.endswith(("}p", "}h"))]
            cleaned = [ln for ln in lines if ln]
            return ("\n".join(cleaned) or "[Empty OpenDocument file]")[:MAX_OFFICE_CHARS]
    except Exception as exc:
        logger.warning("Failed extracting ODF: %s", exc)
        return "[OpenDocument attachment; could not parse XML]"


def extract_text_from_rtf(content: bytes) -> str:
    """Extract readable text from Rich Text Format (.rtf) payloads."""
    raw = content.decode("latin-1", errors="replace")
    # Strip RTF metadata destination groups (fonttbl, colortbl, stylesheet, info, \*)
    stripped = re.sub(r"\{\\(?:fonttbl|colortbl|stylesheet|info|\*)[^{}]*\}", " ", raw, flags=re.IGNORECASE)
    stripped = re.sub(r"\\(?:par|line)\b\s?", "\n", stripped)
    stripped = re.sub(r"\\tab\b\s?", "\t", stripped)
    stripped = re.sub(r"\\[a-zA-Z]+-?\d*\s?", " ", stripped)
    stripped = re.sub(r"[{}]", "", stripped)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in stripped.splitlines()]
    return ("\n".join(ln for ln in lines if ln) or "[Empty RTF document]")[:MAX_OFFICE_CHARS]


def extract_text_from_zip(content: bytes) -> str:
    """List contained filenames and sizes for .zip archive attachments."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            entries = [f"- {info.filename} ({info.file_size} bytes)" for info in zf.infolist()[:100]]
            return ("ZIP Archive Contents:\n" + "\n".join(entries))[:MAX_OFFICE_CHARS]
    except Exception:
        return "[Archive attachment; could not read ZIP directory]"


def extract_legacy_office_strings(content: bytes, filename: str) -> str:
    """Best-effort readable text extraction from legacy binary .doc/.xls/.ppt files."""
    ascii_runs = [m.decode("ascii", errors="ignore").strip() for m in re.findall(rb"[\x20-\x7e]{6,}", content)]
    utf16_runs = []
    for m in re.findall(rb"(?:[\x20-\x7e]\x00){4,}", content):
        try:
            utf16_runs.append(m.decode("utf-16-le", errors="ignore").strip())
        except Exception:
            pass
    combined = "\n".join(dict.fromkeys(utf16_runs + ascii_runs))
    if combined.strip():
        return f"[Legacy Office file: {filename}]\n{combined}"[:MAX_OFFICE_CHARS]
    return f"[Binary Office attachment: {filename} ({len(content)} bytes)]"
