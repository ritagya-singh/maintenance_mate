"""Loads manuals (.md with '## Page N' markers, or .pdf) into page-level chunks.

Each chunk keeps its document, page and section so every answer can cite its source.
"""
from __future__ import annotations
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logging.getLogger("pypdf").setLevel(logging.ERROR)   # font warnings are harmless noise

# Section headings that map to answer parts
KIND_PREFIXES = {
    "safety": "safety",
    "possible causes": "cause",
    "inspection steps": "check",
    "when to stop": "escalate",
}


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


def _parse_pdf(path: Path) -> Document:
    """PDF support: small passages with page numbers, no section typing (kind='note')."""
    from pypdf import PdfReader  # optional dependency
    reader = PdfReader(str(path))
    title = re.sub(r"[_\-]+", " ", re.sub(r"\{[^}]*\}_?", "", path.stem)).strip().title()[:70] or path.stem
    meta = (getattr(reader.metadata, "title", None) or "").strip() if reader.metadata else ""
    if len(meta) >= 6 and sum(ch.isalpha() for ch in meta) >= 6 and meta.lower() not in ("untitled", "microsoft word"):
        title = meta[:70]
    doc = Document(id=path.stem.upper()[:40], title=title, category="Uploaded", purpose="", tools="", ppe="")
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        doc.pages[i] = text
        for j, para in enumerate(_windows(text)):
            doc.chunks.append(Chunk(f"{doc.id}-p{i}-{j}", doc.id, doc.title, i,
                                    f"Page {i}", "note", [para], para))
    return doc


def load_documents(folder: Path) -> dict[str, Document]:
    docs: dict[str, Document] = {}
    for path in sorted(folder.iterdir()):
        if path.suffix == ".md":
            d = _parse_md(path)
        elif path.suffix == ".pdf":
            d = _parse_pdf(path)
        else:
            continue
        docs[d.id] = d
    return docs
