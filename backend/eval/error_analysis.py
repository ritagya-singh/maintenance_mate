"""Classify every miss into a category and count them.

    cd backend
    python eval/run_eval.py --docs data/manuals --labels eval/labels.csv
    python eval/error_analysis.py --per-question per_question.csv --labels eval/labels.csv --docs data/manuals

One command turns "we got 72 percent recall" into "of the seven misses, four were the
right manual on the neighbouring page, two were the wrong manual, one was never
retrieved". That distinction decides what to fix: chunking, ranking, or the threshold.

Categories (exactly one per question, checked in this order)

  label_error               the label names a document that is not in the corpus
  answered_unanswerable     an unanswerable question was answered: the costly error
  refused_but_answerable    the right page was ranked first but the threshold refused it
  same_manual_wrong_page    a different page of the right manual ranked first
  cross_manual_confusion    a different manual ranked first
  lexical_gap               no relevant chunk retrieved, and the question shares no
                            content word with the gold page (wording mismatch)
  not_retrieved             no relevant chunk retrieved, though the wording overlaps
  hit                       right page ranked first and the answer was not refused

The decision columns come from run_eval.py, which runs the real answer builder on the
retrieved chunks. That is what lets this script separate a ranking miss from a
threshold miss.

Writes error_analysis.csv and prints the counts plus a couple of examples per category.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for p in (str(HERE), str(REPO_ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

import baselines                                         # noqa: E402
import run_eval                                          # noqa: E402

CATEGORIES = [
    "hit",
    "label_error",
    "answered_unanswerable",
    "refused_but_answerable",
    "same_manual_wrong_page",
    "cross_manual_confusion",
    "lexical_gap",
    "not_retrieved",
]

FIX = {
    "hit": "-",
    "label_error": "label",
    "answered_unanswerable": "threshold or ranking (it answered what it could not know)",
    "refused_but_answerable": "threshold",
    "same_manual_wrong_page": "chunking",
    "cross_manual_confusion": "ranking",
    "lexical_gap": "retrieval (synonyms, or dense/hybrid)",
    "not_retrieved": "ranking",
}


def parse_top1(top3: str) -> tuple[str, int | None]:
    """'MAN-CMP-01 p3 | MAN-PMP-02 p2' -> ('man-cmp-01', 3)."""
    first = (top3 or "").split("|")[0].strip()
    if not first:
        return "", None
    parts = first.rsplit(" p", 1)
    try:
        return parts[0].strip().lower(), int(parts[1])
    except (IndexError, ValueError):
        return first.lower(), None


def gold_page_text(docs: dict, doc_label: str, pages: set[int]) -> str:
    for d in docs.values():
        if doc_label.lower() and doc_label.lower() in f"{d.id} {d.title}".lower():
            return " ".join(d.pages[p] for p in sorted(pages) if p in d.pages)
    return ""


def classify(row: dict, docs: dict) -> str:
    expect = row["expect"].lower()
    decision = (row.get("decision") or "").strip()
    top1_doc, _top1_page = parse_top1(row.get("top3", ""))
    rank = row.get("rank")
    rank = int(rank) if str(rank).strip().isdigit() else None

    if expect == "refuse":
        return "answered_unanswerable" if decision and decision != "no_evidence" else "hit"

    if not any(row.get("doc", "").lower() in f"{d.id} {d.title}".lower() for d in docs.values()):
        return "label_error"
    if rank == 1:
        return "refused_but_answerable" if decision == "no_evidence" else "hit"

    gold_doc = next((d for d in docs.values()
                     if row.get("doc", "").lower() in f"{d.id} {d.title}".lower()), None)
    if rank is None:
        pages = run_eval.parse_pages(row.get("pages", ""))
        gold = gold_page_text(docs, row.get("doc", ""), pages)
        question_words = set(baselines.tokenize(row["question"]))
        page_words = set(baselines.tokenize(gold))
        return "not_retrieved" if question_words & page_words else "lexical_gap"

    if gold_doc is not None and top1_doc and top1_doc in f"{gold_doc.id} {gold_doc.title}".lower():
        return "same_manual_wrong_page"
    return "cross_manual_confusion"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--per-question", required=True, help="per_question.csv written by run_eval.py")
    ap.add_argument("--labels", required=True, help="the labelled question CSV used for the run")
    ap.add_argument("--docs", required=True, help="folder of manuals, for gold page text")
    ap.add_argument("--system", default="", help="only this system (default: every system in the file)")
    ap.add_argument("--examples", type=int, default=2, help="examples printed per category (default 2)")
    ap.add_argument("--out", default=".", help="folder for error_analysis.csv")
    ap.add_argument("--repo-root", default=str(REPO_ROOT), help="repo root holding backend/app")
    args = ap.parse_args(argv)

    per_question = Path(args.per_question)
    if not per_question.exists():
        raise SystemExit(f"No {per_question}. Run eval/run_eval.py first; it writes per_question.csv.")
    rows = list(csv.DictReader(per_question.read_text(encoding="utf-8").splitlines()))
    if not rows:
        raise SystemExit(f"{per_question} has no rows.")
    if "decision" not in rows[0]:
        raise SystemExit(
            f"{per_question} has no 'decision' column. Re-run eval/run_eval.py with the current "
            "version, which records the answer builder's decision for every question."
        )
    _chunks, docs = baselines.load_chunks(Path(args.docs), Path(args.repo_root))

    systems = sorted({r["system"] for r in rows})
    if args.system:
        systems = [s for s in systems if s == args.system]
        if not systems:
            raise SystemExit(f"No rows for system {args.system!r} in {per_question}.")

    out_rows = []
    for system in systems:
        own = [r for r in rows if r["system"] == system]
        counted = Counter()
        examples: dict[str, list[dict]] = defaultdict(list)
        for row in own:
            category = classify(row, docs)
            counted[category] += 1
            row = dict(row, category=category, fix=FIX[category])
            out_rows.append(row)
            if category != "hit" and len(examples[category]) < args.examples:
                examples[category].append(row)

        misses = len(own) - counted["hit"]
        print(f"\n{system}: {len(own)} questions, {counted['hit']} correct, {misses} misses")
        print(f"  {'category':<24} {'count':>5}  fix")
        for category in CATEGORIES:
            if counted[category]:
                print(f"  {category:<24} {counted[category]:>5}  {FIX[category]}")
        for category in CATEGORIES:
            if category in ("hit", "label_error") or not examples[category]:
                continue
            print(f"\n  examples: {category}")
            for row in examples[category]:
                print(f"    - {row['question']}")
                print(f"        rank={row['rank'] or '-'} score={row['score']} "
                      f"decision={row['decision']} reason={row.get('reason_code', '')}")
                print(f"        top3: {row['top3'] or '-'}")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    fields = ["system", "question", "expect", "category", "fix", "rank", "score", "decision",
              "reason_code", "top3", "doc", "pages"]
    with open(out_dir / "error_analysis.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out_rows)
    print(f"\nwrote {out_dir / 'error_analysis.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
