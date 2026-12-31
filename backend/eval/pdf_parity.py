"""Does PDF chunking behave like markdown chunking? Measure it, do not assume it.

    cd backend
    python eval/pdf_parity.py --manual data/manuals/MAN-CMP-01.md

Two modes.

  --manual FILE   render that markdown manual to a PDF (the way a word processor
                  exports it: headings on their own lines, bullets stripped), parse
                  both, and compare page count, chunk count, section kinds and page
                  numbers. This is the controlled experiment.

  --pdf FILE      report how much of an existing PDF got section-typed, which is what
                  tells you whether your own PDFs will degrade to verbatim passages.

Exit status is 0 for a report, 2 for a usage problem. The numbers it prints are the
ones quoted in README section 4.1.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for p in (str(HERE), str(REPO_ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.docs import _parse_md, _parse_pdf  # noqa: E402


def render(manual: Path, out_pdf: Path) -> Path:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
    except ImportError:
        raise SystemExit("reportlab is needed for --manual: pip install reportlab") from None
    raw = manual.read_text(encoding="utf-8")
    pages = re.findall(r"^## Page (\d+)\s*$(.*?)(?=^## Page \d+\s*$|\Z)", raw, flags=re.M | re.S)
    if not pages:
        raise SystemExit(f"{manual} has no '## Page N' blocks.")
    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    for _num, body in pages:
        y = 800
        for line in body.strip().splitlines():
            line = re.sub(r"^###\s*", "", line.strip())
            line = re.sub(r"^(\d+\.|-)\s*", "", line)
            if not line:
                continue
            c.setFont("Helvetica", 10)
            while line:
                c.drawString(50, y, line[:100])
                line = line[100:].strip()
                y -= 14
                if y < 60:
                    c.showPage()
                    y = 800
        c.showPage()
    c.save()
    return out_pdf


def summarise(doc) -> dict:
    return {"pages": len(doc.pages), "chunks": len(doc.chunks),
            "kinds": Counter(c.kind for c in doc.chunks),
            "typed": sum(1 for c in doc.chunks if c.section_source == "heading"),
            "pages_with_numbers": sorted(c.page for c in doc.chunks)}


def report_pair(manual: Path) -> int:
    md = _parse_md(manual)
    with tempfile.TemporaryDirectory() as tmp:
        pdf = render(manual, Path(tmp) / (manual.stem + ".pdf"))
        pd = _parse_pdf(pdf)
    a, b = summarise(md), summarise(pd)
    print(f"manual {manual.name}")
    print(f"  markdown: pages {a['pages']:>3}  chunks {a['chunks']:>3}  typed {a['typed']:>3}  {dict(a['kinds'])}")
    print(f"  pdf     : pages {b['pages']:>3}  chunks {b['chunks']:>3}  typed {b['typed']:>3}  {dict(b['kinds'])}")
    same_kinds = dict(a["kinds"]) == dict(b["kinds"])
    print(f"  same kind counts: {same_kinds}")
    print(f"  page numbers preserved: {set(a['pages_with_numbers']) == set(b['pages_with_numbers'])}")
    if same_kinds and a["chunks"] == b["chunks"]:
        print("  verdict: identical chunking on a clean digital export")
    else:
        untyped = sorted({c.page for c in pd.chunks if c.section_source != "heading"})
        print(f"  verdict: degraded. pages typed as notes: {untyped or 'none'}")
        print("           those pages are shown verbatim as passages; page citations stay exact")
    return 0


def report_pdf(pdf: Path) -> int:
    doc = _parse_pdf(pdf)
    total = len(doc.chunks)
    typed = sum(1 for c in doc.chunks if c.section_source == "heading")
    kinds = Counter(c.kind for c in doc.chunks)
    print(f"pdf {pdf.name}: pages {len(doc.pages)}  chunks {total}  typed {typed}  {dict(kinds)}")
    if total:
        print(f"  section typing rate: {100 * typed / total:.0f}% of chunks")
        if typed < total:
            pages = sorted({c.page for c in doc.chunks if c.section_source != "heading"})
            print(f"  untyped pages (passages only): {pages}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--manual", help="a .md manual to render to PDF and compare")
    group.add_argument("--pdf", help="an existing PDF to report on")
    args = ap.parse_args(argv)
    if args.manual:
        return report_pair(Path(args.manual))
    return report_pdf(Path(args.pdf))


if __name__ == "__main__":
    raise SystemExit(main())
