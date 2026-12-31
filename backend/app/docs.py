"""Loads manuals (.md with '## Page N' markers, or .pdf) into page-level chunks.

Each chunk keeps its document, page and section so every answer can cite its source.

Markdown and PDF are handled as consistently as the two formats allow:

  * both produce page-level chunks that know their document, page and section;
  * both are section-typed (cause / check / safety / escalate / note) when the
    heading text is present in the source;
  * a markdown file states its headings explicitly, so typing is exact. A PDF only
    carries headings as ordinary text, so typing is *attempted* from short lines
    that begin with a known heading phrase. Where that fails the chunk is typed
    'note' and is shown to the user verbatim as a passage instead of being split
    into causes and steps. Page numbers stay exact either way, so a citation is
    never lost, only the structured presentation. README section 4 states the
    measured effect of that degradation.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logging.getLogger("pypdf").setLevel(logging.ERROR)   # font warnings are harmless noise

log = logging.getLogger(__name__)

# Section headings that map to answer parts
KIND_PREFIXES = {
    "safety": "safety",
    "possible causes": "cause",
    "inspection steps": "check",
    "when to stop": "escalate",
}

# Files in the manuals folder that are documentation, not manuals.
SKIP_STEMS = {"readme", "index", "license", "notes"}

# Warnings from the most recent load_documents() call: skipped files, empty manuals.
LAST_WARNINGS: list[str] = []


class ManualsError(RuntimeError):
    """Raised when the manuals folder cannot be used. The message is the whole fix."""


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    doc_title: str
    page: int
    section: str
    kind: str          # cause | check | safety | escalate | note
    items: list[str]   # bullet or numbered items
    text: str          # searchable text (section + items)
    section_source: str = "heading"   # heading | page  (page = untyped PDF passage)


@dataclass
class Document:
    id: str
    title: str
    category: str
    purpose: str
    tools: str
    ppe: str
    pages: dict[int, str] = field(default_factory=dict)  # page -> raw text
    chunks: list[Chunk] = field(default_factory=list)


def _front_matter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        return {}, raw
    _, fm, body = raw.split("---", 2)
    meta = {}
    for line in fm.strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, body


def _kind(section: str) -> str:
    s = section.lower()
    for prefix, kind in KIND_PREFIXES.items():
        if s.startswith(prefix):
            return kind
    return "note"


def _parse_md(path: Path) -> Document:
    meta, body = _front_matter(path.read_text(encoding="utf-8"))
    doc = Document(
        id=meta.get("id", path.stem), title=meta.get("title", path.stem),
        category=meta.get("category", "General"), purpose=meta.get("purpose", ""),
        tools=meta.get("tools", ""), ppe=meta.get("ppe", ""),
    )
    for page_block in re.findall(r"^## Page (\d+)\s*$(.*?)(?=^## Page \d+\s*$|\Z)", body, flags=re.M | re.S):
        page = int(page_block[0])
        text = page_block[1].strip()
        doc.pages[page] = text
        for sec in re.findall(r"^### (.+?)\s*$(.*?)(?=^### |\Z)", text, flags=re.M | re.S):
            title, content = sec[0].strip(), sec[1].strip()
            items = [re.sub(r"^(\d+\.|-)\s+", "", ln.strip())
                     for ln in content.splitlines() if re.match(r"^\s*(\d+\.|-)\s+", ln)]
            if not items and content:
                items = [content]
            doc.chunks.append(Chunk(
                chunk_id=f"{doc.id}-p{page}-{len(doc.chunks)}", doc_id=doc.id,
                doc_title=doc.title, page=page, section=title, kind=_kind(title),
                items=items, text=f"{title}. " + " ".join(items),
            ))
    return doc


def _windows(text: str, size: int = 700) -> list[str]:
    """Split messy PDF page text into small passages, preferring sentence boundaries."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    pieces = []
    for sent in re.split(r"(?<=[.!?;:])\s+(?=[A-Z0-9\u2022\-])", text):
        while len(sent) > size * 1.5:          # table-like text with no punctuation
            cut = sent.rfind(" ", 0, size)
            if cut <= 0:
                cut = size
            pieces.append(sent[:cut]); sent = sent[cut:].strip()
        pieces.append(sent)
    out, cur = [], ""
    for p in pieces:
        if cur and len(cur) + len(p) + 1 > size:
            out.append(cur)
            cur = (cur[-200:].split(". ")[-1] + " " + p) if len(cur) > 200 else p   # small overlap
        else:
            cur = (cur + " " + p).strip()
    if cur:
        out.append(cur)
    return out


HEADING_LINE = re.compile(
    r"^\s*(possible causes|inspection steps|safety|when to stop and escalate)\b[:\-\u2013]?\s*(.*)$",
    re.IGNORECASE,
)


def _pdf_sections(page_text: str) -> list[tuple[str | None, str]]:
    """Split one PDF page into (heading, body) runs using heading-like short lines.

    This is the section-typing attempt for PDFs. A line qualifies as a heading when
    it starts with one of the four phrases the markdown parser uses and is short
    enough to be a heading rather than a sentence (<= 90 characters). Everything
    between two headings belongs to the heading above it.
    """
    sections: list[tuple[str | None, str]] = []
    heading: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if buf:
            body = " ".join(buf).strip()
            if body:
                sections.append((heading, body))
            buf.clear()

    for raw_line in page_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = HEADING_LINE.match(line)
        if match and len(line) <= 90:
            flush()
            phrase = match.group(1).lower()
            subtitle = (match.group(2) or "").strip(" :-")
            canonical = {"possible causes": "Possible causes",
                         "inspection steps": "Inspection steps",
                         "safety": "Safety",
                         "when to stop and escalate": "When to stop and escalate"}[phrase]
            heading = f"{canonical}: {subtitle}"[:90] if subtitle else canonical
            continue
        buf.append(line)
    flush()
    if not sections and page_text.strip():
        sections.append((None, re.sub(r"\s+", " ", page_text).strip()))
    return sections


def _parse_pdf(path: Path) -> Document:
    """PDF support: page-level passages with page numbers and attempted section typing."""
    try:
        from pypdf import PdfReader  # optional dependency
    except ImportError:  # pragma: no cover - environment dependent
        raise ManualsError(
            f"Cannot read {path.name}: pypdf is not installed. Run "
            f"'pip install pypdf fonttools' (both are in requirements.txt) or convert "
            f"the file to markdown, which is the better-supported format."
        ) from None
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise ManualsError(
            f"Cannot open {path.name} as a PDF ({exc.__class__.__name__}). If it is a "
            f"scanned document, run OCR first and save it as .md or as a text PDF."
        ) from None

    title = re.sub(r"[_\-]+", " ", re.sub(r"\{[^}]*\}_?", "", path.stem)).strip().title()[:70] or path.stem
    meta = (getattr(reader.metadata, "title", None) or "").strip() if reader.metadata else ""
    if len(meta) >= 6 and sum(ch.isalpha() for ch in meta) >= 6 and meta.lower() not in ("untitled", "microsoft word"):
        title = meta[:70]
    doc = Document(id=path.stem.upper()[:40], title=title, category="Uploaded", purpose="", tools="", ppe="")
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        doc.pages[i] = text
        for heading, body in _pdf_sections(text):
            kind = _kind(heading) if heading else "note"
            for para in _windows(body):
                doc.chunks.append(Chunk(
                    chunk_id=f"{doc.id}-p{i}-{len(doc.chunks)}",
                    doc_id=doc.id, doc_title=doc.title, page=i,
                    section=heading or f"Page {i}", kind=kind,
                    items=[para],
                    text=f"{heading}. {para}" if heading else para,
                    section_source="heading" if heading else "page",
                ))
    return doc


def _manuals_hint(folder: Path) -> str:
    return (
        f"No manuals found at {folder}.\n"
        f"Fix it one of these ways:\n"
        f"  1. put your .md or .pdf manuals in {folder} (create the folder if it is missing),\n"
        f"  2. point MANUALS_DIR at the folder that already holds them:\n"
        f"       MANUALS_DIR=/path/to/manuals uvicorn app.main:app\n"
        f"  3. or start from the three synthetic sample manuals that ship with this repo:\n"
        f"       cp eval/fixtures/manuals/*.md data/manuals/\n"
        f"Each .md manual needs a '## Page N' heading per page; see "
        f"backend/data/manuals/README.md for the format."
    )


def load_documents(folder: Path) -> dict[str, Document]:
    """Load every .md/.pdf manual in `folder`.

    Raises ManualsError with an actionable message instead of letting a bare
    FileNotFoundError traceback reach the user. Files that cannot be parsed are
    reported and skipped; if nothing loads, that is a ManualsError too.
    """
    global LAST_WARNINGS
    folder = Path(folder)
    LAST_WARNINGS = []
    if not folder.exists():
        raise ManualsError(_manuals_hint(folder))
    if not folder.is_dir():
        raise ManualsError(f"{folder} is a file, not a folder. Set MANUALS_DIR to the folder that holds the manuals.")

    docs: dict[str, Document] = {}
    problems: list[str] = []
    for path in sorted(folder.iterdir()):
        if path.name.startswith("."):
            continue
        if path.stem.lower() in SKIP_STEMS or path.stem.lower().startswith("readme"):
            continue
        try:
            if path.suffix.lower() == ".md":
                d = _parse_md(path)
            elif path.suffix.lower() == ".pdf":
                d = _parse_pdf(path)
            else:
                continue
        except ManualsError as exc:
            problems.append(str(exc))
            log.warning("%s", exc)
            continue
        except Exception as exc:                      # a malformed file must not stop the rest
            msg = (f"Skipped {path.name}: could not parse it ({exc.__class__.__name__}: {exc}). "
                   f"Check the front matter and the '## Page N' headings.")
            problems.append(msg)
            log.warning("%s", msg)
            continue
        if not d.chunks:
            msg = (f"{path.name} loaded but produced no chunks. A .md manual needs at least one "
                   f"'## Page N' block with a '### ' section under it.")
            problems.append(msg)
            log.warning("%s", msg)
            continue
        docs[d.id] = d

    LAST_WARNINGS = problems
    if not docs:
        detail = ("\nWhat went wrong:\n  - " + "\n  - ".join(problems)) if problems else ""
        raise ManualsError(_manuals_hint(folder) + detail)
    return docs
