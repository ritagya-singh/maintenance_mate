"""The loader: shipped corpus, clear errors, and PDF/markdown chunking parity."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.docs import Chunk, ManualsError, _parse_pdf, _pdf_sections, load_documents

BACKEND = Path(__file__).resolve().parent.parent


def test_sample_corpus_loads(corpus_dir):
    """The pinned samples in eval/fixtures/manuals load with the expected three ids."""
    docs = load_documents(corpus_dir)
    assert set(docs) == {"MAN-CMP-01", "MAN-PMP-02", "MAN-GBX-03"}
    assert sum(len(d.chunks) for d in docs.values()) > 30
    for doc in docs.values():
        assert doc.pages and doc.chunks
        assert all(c.page in doc.pages for c in doc.chunks)


def test_markdown_chunks_are_section_typed(corpus_dir):
    docs = load_documents(corpus_dir)
    kinds = {c.kind for d in docs.values() for c in d.chunks}
    assert {"safety", "cause", "check", "escalate"} <= kinds
    cause = next(c for c in docs["MAN-CMP-01"].chunks if c.kind == "cause")
    assert cause.section_source == "heading"
    assert cause.section.lower().startswith("possible causes")
    assert cause.items and cause.chunk_id.startswith(f"{cause.doc_id}-p{cause.page}-")


def test_chunk_ids_are_unique(corpus_dir):
    docs = load_documents(corpus_dir)
    ids = [c.chunk_id for d in docs.values() for c in d.chunks]
    assert len(ids) == len(set(ids))


def test_readme_in_the_manuals_folder_is_skipped(corpus_dir):
    docs = load_documents(corpus_dir)
    assert "README" not in docs
    assert all("readme" not in d.id.lower() for d in docs.values())


def test_missing_folder_raises_an_actionable_error(tmp_path):
    missing = tmp_path / "nope"
    with pytest.raises(ManualsError) as exc:
        load_documents(missing)
    msg = str(exc.value)
    assert str(missing) in msg
    assert "MANUALS_DIR" in msg              # names the fix
    assert "eval/fixtures/manuals" in msg    # and the way to get sample data
    assert "Traceback" not in msg


def test_empty_folder_raises_the_same_kind_of_error(tmp_path):
    with pytest.raises(ManualsError) as exc:
        load_documents(tmp_path)
    assert "No manuals found" in str(exc.value)


def test_a_broken_manual_is_reported_not_fatal(tmp_path):
    (tmp_path / "broken.md").write_text("---\nid: BROKEN\ntitle: Broken\n---\nno pages here\n", encoding="utf-8")
    with pytest.raises(ManualsError) as exc:
        load_documents(tmp_path)
    assert "broken.md" in str(exc.value)
    assert "## Page N" in str(exc.value)


def test_a_good_manual_survives_a_broken_neighbour(tmp_path, corpus_dir):
    good = (corpus_dir / "MAN-CMP-01.md").read_text(encoding="utf-8")
    (tmp_path / "MAN-CMP-01.md").write_text(good, encoding="utf-8")
    (tmp_path / "broken.md").write_text("not a manual", encoding="utf-8")
    docs = load_documents(tmp_path)
    assert set(docs) == {"MAN-CMP-01"}
    from app import docs as docs_mod
    assert any("broken.md" in w for w in docs_mod.LAST_WARNINGS)


def _make_pdf(path: Path, lines: list[str]) -> Path:
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    c = canvas.Canvas(str(path))
    y = 780
    for line in lines:
        c.drawString(72, y, line)
        y -= 16
    c.save()
    return path


def test_pdf_headings_are_typed_like_markdown(tmp_path):
    pdf = _make_pdf(tmp_path / "seal.pdf", [
        "Possible causes: oil leakage at the output seal",
        "A worn lip seal lets oil escape when the shaft runs warm.",
        "Inspection steps: seal replacement",
        "Isolate the gearbox and lock out the drive before removing the guard.",
    ])
    doc = _parse_pdf(pdf)
    assert doc.pages and doc.chunks
    kinds = {c.kind for c in doc.chunks}
    assert "cause" in kinds and "check" in kinds
    cause = next(c for c in doc.chunks if c.kind == "cause")
    assert cause.page == 1
    assert cause.section.lower().startswith("possible causes")
    assert cause.section_source == "heading"
    assert "worn lip seal" in cause.text.lower()


def test_pdf_without_headings_degrades_to_notes(tmp_path):
    pdf = _make_pdf(tmp_path / "flat.pdf", ["Inspect the output shaft seal for oil seepage when the gearbox runs warm."])
    doc = _parse_pdf(pdf)
    assert doc.chunks
    assert all(c.kind == "note" for c in doc.chunks)
    assert all(c.section_source == "page" for c in doc.chunks)
    assert doc.chunks[0].page == 1


def test_pdf_sections_split_on_heading_lines():
    text = ("Safety\nIsolate and lock out before work.\n"
            "Possible causes: bearing wear\nBearing clearance lets the shaft hammer.\n"
            "Inspection steps: vibration\nMeasure vibration in mm/s RMS.")
    sections = _pdf_sections(text)
    assert [h for h, _ in sections] == ["Safety", "Possible causes: bearing wear", "Inspection steps: vibration"]
    assert sections[1][1].startswith("Bearing clearance")


def test_sample_copies_in_the_manuals_folder_match_the_fixtures():
    """Where the samples are still in data/manuals, they must equal the pinned copies.

    Skips once you have replaced the samples with real manuals, which is the point of
    keeping the test corpus in eval/fixtures/manuals.
    """
    samples = BACKEND / "data" / "manuals"
    fixtures = BACKEND / "eval" / "fixtures" / "manuals"
    present = [p for p in sorted(samples.glob("*.md")) if not p.name.lower().startswith("readme")]
    if not present:
        pytest.skip("data/manuals no longer holds the sample manuals")
    for path in present:
        twin = fixtures / path.name
        assert twin.exists(), f"{path.name} missing from eval/fixtures/manuals"
        assert twin.read_text(encoding="utf-8") == path.read_text(encoding="utf-8")


def test_chunk_dataclass_defaults_are_backwards_compatible():
    c = Chunk("x-p1-0", "X", "Title", 1, "Safety", "safety", ["a"], "Safety. a")
    assert c.section_source == "heading"


def test_service_stops_with_the_message_and_no_traceback(tmp_path):
    """Starting the service on an empty corpus prints the fix, not a traceback."""
    env = dict(os.environ, MANUALS_DIR=str(tmp_path / "missing"))
    out = subprocess.run([sys.executable, "-c", "import app.main"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 1
    assert "Maintenance Mate cannot start" in out.stderr
    assert "MANUALS_DIR" in out.stderr
    assert "Traceback" not in out.stderr
