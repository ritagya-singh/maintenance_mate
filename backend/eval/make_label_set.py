"""Build or check the labelled question set the eval expects.

The eval needs one row per question with the document and the page that actually
answer it. This script turns a bare list of questions into that format, checks a
finished file against the manuals, and can suggest a page for each question so
labelling is a matter of confirming rather than searching.

Schema
------
The eval reads four columns. Extra columns are ignored, so notes are welcome.

  question   the technician's wording, exactly as they would type it. Do not
             clean it up: the whole point is to measure the wording people use.
  expect     "answer" if the manuals contain the answer, "refuse" if they do not.
  doc        for answer rows: part of the document id or title, e.g. MAN-CMP-01
             or "compressor". Leave empty on refuse rows.
  pages      for answer rows: the page or pages that answer it, e.g. 3 or 3,4
             or 3-5. Leave empty on refuse rows.

Rules that make the numbers mean something
------------------------------------------
* One row is one question, and the page must actually contain the answer. If two
  pages both answer it, list both.
* Refuse rows are questions the manuals genuinely cannot answer. Mix in questions
  from a neighbouring domain (a different machine type, a price, a manufacturer,
  a procedure the manuals never cover). All-chocolate-cake refuse rows make the
  AUROC look far better than it will be on real traffic.
* Keep a rough balance: at least a third of the rows should be refuse rows,
  otherwise the abstention metrics have nothing to separate.
* Do not tune the questions against the retriever's output. Write them first,
  then run the eval once.

Usage
-----
  # 1. start from a bare list of questions (only a 'question' column is required)
  python eval/make_label_set.py --questions my_questions.csv --out eval/labels.csv --assist

  # 2. open eval/labels.csv, confirm doc/pages from the suggestion column, save

  # 3. check the finished file against the manuals before trusting any number
  python eval/make_label_set.py --check eval/labels.csv --docs data/manuals

  # 4. run the eval
  python eval/run_eval.py --docs data/manuals --labels eval/labels.csv

  # print the ten-row worked example (also in eval/fixtures/labels.example10.csv)
  python eval/make_label_set.py --example
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

FIELDS = ["question", "expect", "doc", "pages"]
EXTRA = ["suggested_doc", "suggested_pages", "note"]

# Ten rows on the bundled synthetic manuals: generic industrial content, so it is
# safe to ship and it runs as-is. Six answer rows and four refuse rows, with two
# of the refuse rows deliberately close to the domain.
EXAMPLE_10 = [
    ("Discharge air temperature is above 110 degrees, what should I check", "answer", "MAN-CMP-01", "3"),
    ("Compressor does not unload when the receiver is full", "answer", "MAN-CMP-01", "8"),
    ("Pump sounds like it is pumping gravel and the flow is erratic", "answer", "MAN-PMP-02", "4"),
    ("Bearing housing temperature is 85 degrees, is that acceptable", "answer", "MAN-PMP-02", "6"),
    ("How do I check backlash on the gearbox", "answer", "MAN-GBX-03", "7"),
    ("What oil grade goes in the gearbox", "answer", "MAN-GBX-03", "2"),
    ("What tyre pressure should a forklift run at", "refuse", "", ""),
    ("What is the price of a new 15 kW motor", "refuse", "", ""),
    ("How do I calibrate a laboratory pH meter", "refuse", "", ""),
    ("How do I reset the password on the plant wifi router", "refuse", "", ""),
]


# ------------------------------------------------------------------ input ----

def _read_csv(path: Path) -> tuple[list[str], list[dict]]:
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise SystemExit(f"{path} is empty.")
    delim = max([",", ";", "\t"], key=lambda d: lines[0].count(d))
    reader = csv.DictReader(lines, delimiter=delim)
    header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
    rows = []
    for n, raw_row in enumerate(reader, start=2):
        extra = raw_row.pop(None, None)
        if extra and header:
            # more fields than the header: an unquoted comma in the question.
            # Put the overflow back on the last column instead of dropping it.
            last = reader.fieldnames[-1]
            raw_row[last] = delim.join([raw_row.get(last, "")] + list(extra))
            print(f"note: line {n} had more fields than the header (unquoted comma?); "
                  f"kept the text in the last column", file=sys.stderr)
        row = {}
        for k, v in raw_row.items():
            row[(k or "").strip().lower()] = (v if isinstance(v, str) else delim.join(v or [])).strip()
        rows.append(row)
    return header, rows


# ------------------------------------------------------------------ check ----

def check(rows: list[dict], docs: dict | None) -> list[str]:
    """Return a list of problems. Empty means the file is usable."""
    problems = []
    seen = set()
    if not rows:
        return ["no rows"]
    for n, row in enumerate(rows, start=2):
        q = row.get("question", "").strip()
        expect = row.get("expect", "").strip().lower()
        doc = row.get("doc", "").strip()
        pages = row.get("pages", "").strip()
        if not q:
            problems.append(f"line {n}: empty question")
            continue
        if q.lower() in seen:
            problems.append(f"line {n}: duplicate question {q[:60]!r}")
        seen.add(q.lower())
        if expect not in ("answer", "refuse"):
            problems.append(f"line {n}: expect is {expect!r}, must be 'answer' or 'refuse'")
            continue
        if expect == "refuse":
            if doc or pages:
                problems.append(f"line {n}: a refuse row must leave doc and pages empty")
            continue
        if not doc:
            problems.append(f"line {n}: answer row has no doc")
        if not pages:
            problems.append(f"line {n}: answer row has no pages")
            continue
        try:
            wanted = _parse_pages(pages)
        except ValueError:
            problems.append(f"line {n}: pages {pages!r} is not 3 / 3,4 / 3-5")
            continue
        if docs is None:
            continue
        match = [d for d in docs.values()
                 if doc.lower() in d.id.lower() or doc.lower() in d.title.lower()]
        if not match:
            problems.append(f"line {n}: no document matches doc {doc!r}; "
                            f"available: {', '.join(sorted(d.id for d in docs.values()))}")
            continue
        known = set().union(*(set(d.pages) for d in match))
        missing = sorted(p for p in wanted if p not in known)
        if missing:
            problems.append(f"line {n}: {doc} has no page {missing}; pages are "
                            f"{min(known)}-{max(known)}")
    n_ans = sum(1 for r in rows if r.get("expect", "").strip().lower() == "answer")
    n_ref = len(rows) - n_ans
    if n_ref == 0:
        problems.append("no refuse rows: the abstention metrics cannot be computed")
    elif n_ref < len(rows) / 3:
        problems.append(f"only {n_ref} of {len(rows)} rows are refuse; aim for at least a third")
    if n_ans and len(rows) < 20:
        problems.append(f"{len(rows)} rows is small; every error moves recall by "
                        f"{100 / n_ans:.0f} points")
    return problems


def _parse_pages(text: str) -> set[int]:
    pages: set[int] = set()
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(part))
    return pages


# ------------------------------------------------------------------ build ----

def suggest(rows: list[dict], chunks: list, k: int = 3) -> None:
    """Fill suggested_doc / suggested_pages from a BM25 pass, for a human to confirm."""
    import baselines
    bm = baselines.BM25(chunks)
    for row in rows:
        if row.get("doc") and row.get("pages"):
            row["suggested_doc"] = row["doc"]
            row["suggested_pages"] = row["pages"]
            continue
        hits = bm.search(row["question"], k=k)
        seen: list[tuple[str, int]] = []
        for chunk, _score in hits:
            key = (chunk.doc_id, chunk.page)
            if key not in seen:
                seen.append(key)
        row["suggested_doc"] = seen[0][0] if seen else ""
        row["suggested_pages"] = "; ".join(f"{d} p{p}" for d, p in seen)
        row.setdefault("note", "")


def write(rows: list[dict], out: Path) -> None:
    cols = FIELDS + [c for c in EXTRA if any(r.get(c) for r in rows)]
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({c: row.get(c, "") for c in cols})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", help="CSV with at least a 'question' column")
    ap.add_argument("--check", metavar="LABELS", help="validate an existing label file")
    ap.add_argument("--out", help="where to write the label file")
    ap.add_argument("--docs", help="manual folder, needed for page validation and suggestions")
    ap.add_argument("--assist", action="store_true", help="suggest doc and page for each question")
    ap.add_argument("--example", action="store_true", help="print the ten-row worked example and exit")
    args = ap.parse_args(argv)

    if args.example:
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(FIELDS)
        w.writerows(EXAMPLE_10)
        return 0

    docs = None
    chunks = []
    if args.docs:
        import baselines
        chunks, docs = baselines.load_chunks(Path(args.docs), REPO_ROOT)

    if args.check:
        _header, rows = _read_csv(Path(args.check))
        problems = check(rows, docs)
        n_ans = sum(1 for r in rows if r.get("expect", "").strip().lower() == "answer")
        n_ref = sum(1 for r in rows if r.get("expect", "").strip().lower() == "refuse")
        n_unset = len(rows) - n_ans - n_ref
        summary = f"{args.check}: {len(rows)} rows, {n_ans} answer, {n_ref} refuse"
        if n_unset:
            summary += f", {n_unset} with expect not set yet"
        print(summary)
        if problems:
            print(f"\n{len(problems)} problem(s):")
            for p in problems:
                print("  - " + p)
            return 1
        print("no problems found")
        return 0

    if not args.questions:
        ap.error("give --questions, --check or --example")
    _header, rows = _read_csv(Path(args.questions))
    for row in rows:
        row.setdefault("expect", "")
        row.setdefault("doc", "")
        row.setdefault("pages", "")
        if row["expect"] and row["expect"].lower() not in ("answer", "refuse"):
            raise SystemExit(f"expect must be 'answer' or 'refuse', got {row['expect']!r}")

    if args.assist:
        if not chunks:
            ap.error("--assist needs --docs so it can look pages up")
        suggest(rows, chunks)
        unlabelled = sum(1 for r in rows if not (r["doc"] and r["pages"]))
        print(f"{unlabelled} row(s) still need doc and pages confirmed from the suggestion column")

    if not args.out:
        ap.error("give --out to write the label file")
    write(rows, Path(args.out))
    print(f"wrote {args.out} ({len(rows)} rows)")
    print(f"next: python eval/make_label_set.py --check {args.out} --docs {args.docs or '<manuals>'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
