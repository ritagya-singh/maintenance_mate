"""Miss classification: each category is produced by a row that should produce it."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

EVAL = Path(__file__).resolve().parent.parent / "eval"
if str(EVAL) not in sys.path:
    sys.path.insert(0, str(EVAL))

import error_analysis  # noqa: E402


DOCS = {
    "MAN-CMP-01": SimpleNamespace(id="MAN-CMP-01", title="Reciprocating Air Compressor",
                                  pages={3: "high discharge temperature intercooler fouled fins"}),
    "MAN-PMP-02": SimpleNamespace(id="MAN-PMP-02", title="Centrifugal Process Pump",
                                  pages={4: "cavitation low npsh available suction strainer"}),
}


def row(**kw):
    base = {"expect": "answer", "decision": "answered", "rank": "1", "score": "6.0",
            "top3": "MAN-CMP-01 p3 | MAN-PMP-02 p4", "doc": "MAN-CMP-01", "pages": "3",
            "question": "discharge temperature is high"}
    base.update(kw)
    return base


def test_hit():
    assert error_analysis.classify(row(), DOCS) == "hit"


def test_answered_unanswerable():
    assert error_analysis.classify(row(expect="refuse", decision="answered", doc="", pages=""), DOCS) == "answered_unanswerable"


def test_refused_but_answerable():
    assert error_analysis.classify(row(decision="no_evidence"), DOCS) == "refused_but_answerable"


def test_same_manual_wrong_page():
    assert error_analysis.classify(row(rank="2"), DOCS) == "same_manual_wrong_page"


def test_cross_manual_confusion():
    assert error_analysis.classify(row(rank="2", top3="MAN-PMP-02 p4 | MAN-CMP-01 p3"), DOCS) == "cross_manual_confusion"


def test_lexical_gap():
    out = error_analysis.classify(row(rank="", top3="MAN-PMP-02 p4", question="gearbox whining loudly"), DOCS)
    assert out == "lexical_gap"


def test_not_retrieved():
    out = error_analysis.classify(row(rank="", top3="MAN-PMP-02 p4", question="discharge temperature intercooler"), DOCS)
    assert out == "not_retrieved"


def test_label_error():
    assert error_analysis.classify(row(doc="MAN-NOPE-09"), DOCS) == "label_error"


def test_parse_top1():
    assert error_analysis.parse_top1("MAN-CMP-01 p3 | MAN-PMP-02 p4") == ("man-cmp-01", 3)
    assert error_analysis.parse_top1("") == ("", None)


def test_every_category_has_a_fix_note():
    for category in error_analysis.CATEGORIES:
        assert error_analysis.FIX[category]
