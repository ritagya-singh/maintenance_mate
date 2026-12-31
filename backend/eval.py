"""Measure retrieval on your own question list. No LLM is called, so it costs nothing and is repeatable.

This is the original, single-file script. It still works, and it is the quickest check
on a handful of questions. The fuller harness is in eval/ (baselines, abstention
metrics, answer-level metrics, error analysis); run that when you want numbers for the
README.

Usage (from the backend folder, venv active):
    python eval.py eval_questions.csv

CSV columns:  question,expect,doc,pages
  expect : answer  (the manuals contain the answer)  or  refuse  (they do not)
  doc    : part of the document name or id, e.g. MAN-CMP-01   (leave empty for refuse rows)
  pages  : correct page(s), e.g. 32  or  32,33  or  32-34   (leave empty for refuse rows)

Reports:
  Hit@1 / @3 / @5 : share of 'answer' questions where a correct doc+page is among the top 1/3/5 passages
  Accepted        : share of 'answer' questions the app would answer (not refuse)
  Refused OK      : share of 'refuse' questions the app correctly refuses

The refusal threshold is the one in config.json (MIN_SCORE_BM25 overrides it), so this
script and the service always agree about what counts as "no evidence".
"""
import csv
import sys
from pathlib import Path

from app import config
from app.answer import build_answer
from app.docs import ManualsError, load_documents
from app.retrieval import build_retriever

MANUALS = config.manuals_dir()


def parse_pages(text: str) -> set[int]:
    pages = set()
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(part))
    return pages


def load_rows(path: str) -> list[dict]:
    raw = Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16")                      # Notepad "Unicode" / PowerShell 5 default
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        sys.exit("The file is empty.")
    delim = max([",", ";", "\t"], key=lambda d: lines[0].count(d))   # Excel in some regions uses ;
    reader = csv.reader(lines, delimiter=delim)
    header = [h.strip().strip('"').lower() for h in next(reader)]
    need = {"question", "expect", "doc", "pages"}
    if not need <= set(header):
        sys.exit(f"The first line of the file must be: question,expect,doc,pages\n"
                 f"I found: {lines[0][:120]!r}\nFix the first line and run again.")
    rows = []
    for n, cells in enumerate(reader, start=2):
        row = {h: (cells[i].strip() if i < len(cells) else "") for i, h in enumerate(header)}
        if row["expect"].lower() not in ("answer", "refuse"):
            print(f"Skipping line {n}: second column must be 'answer' or 'refuse' -> {lines[n - 1][:70]!r}")
            continue
        rows.append(row)
    if not rows:
        sys.exit("No usable question rows found.")
    return rows


def main(path: str):
    try:
        docs = load_documents(MANUALS)
    except ManualsError as exc:
        sys.exit(str(exc))
    retriever = build_retriever([c for d in docs.values() for c in d.chunks])
    rows = load_rows(path)
    out, ans_rows, ref_rows = [], [], []
    for r in rows:
        q, expect = r["question"].strip(), r["expect"].strip().lower()
        hits = retriever.search(q, k=10)
        answer = build_answer(hits, docs, retriever.name, q)
        status = answer["status"]
        if expect == "refuse":
            ok = status == "no_evidence"
            ref_rows.append(ok)
            out.append({"question": q, "expect": expect, "result": "PASS" if ok else "MISS", "rank": "",
                        "decision": status, "reason_code": answer["reason_code"],
                        "top3": " | ".join(f"{c.doc_id} p{c.page}" for c, _ in hits[:3])})
            continue
        want_doc, want_pages = r["doc"].strip().lower(), parse_pages(r["pages"])
        rank = next((i for i, (c, _) in enumerate(hits, 1)
                     if want_doc in (c.doc_id + " " + c.doc_title).lower() and c.page in want_pages), None)
        ans_rows.append({"rank": rank, "accepted": status != "no_evidence"})
        out.append({"question": q, "expect": expect, "result": "PASS" if rank and rank <= 3 and status != "no_evidence" else "MISS",
                    "rank": rank or "-", "decision": status, "reason_code": answer["reason_code"],
                    "top3": " | ".join(f"{c.doc_id} p{c.page}" for c, _ in hits[:3])})

    def pct(n, d): return f"{100 * n / d:.0f}% ({n}/{d})" if d else "n/a"
    n = len(ans_rows)
    print(f"\nRetriever: {retriever.name} | documents: {len(docs)} | questions: {len(rows)}"
          f" | threshold: {config.min_score(retriever.name)}\n")
    for k in (1, 3, 5):
        print(f"Hit@{k}".ljust(12), pct(sum(1 for a in ans_rows if a["rank"] and a["rank"] <= k), n))
    print("Accepted".ljust(12), pct(sum(a["accepted"] for a in ans_rows), n), " (answer questions the app did not refuse)")
    print("Refused OK".ljust(12), pct(sum(ref_rows), len(ref_rows)), " (off-topic questions correctly refused)\n")
    misses = [o for o in out if o["result"] == "MISS"]
    print(f"Misses ({len(misses)}):" if misses else "No misses.")
    for m in misses:
        print(f"  - [{m['expect']}] {m['question']}\n      rank={m['rank']} decision={m['decision']} "
              f"reason={m['reason_code']} top3: {m['top3']}")
    with open("eval_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader(); w.writerows(out)
    print("\nFull results saved to eval_results.csv")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python eval.py eval_questions.csv")
    main(sys.argv[1])
