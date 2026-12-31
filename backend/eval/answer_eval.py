"""Answer-level evaluation: one command, one row of answer-quality numbers.

    cd backend
    python eval/answer_eval.py --docs data/manuals --labels eval/labels.csv

The retrieval eval (run_eval.py) answers "was the right page retrieved". This one
answers the next question: given the pages it retrieved, is the answer it produced
correct and traceable? It runs the real answer builder, app/answer.py, so what it
measures is what the service does.

What is measured (definitions in eval/answer_metrics.py)

  page_correct      a cited source is the labelled document and page
  citation_support  share of answer items that are verbatim substrings of the chunk
                    they cite; a fabricated or mis-attributed claim shows up here
  answer_accuracy   strict: did not refuse, right page, and every item traceable
  covers_page       the answer mentions at least half the gold page's content words
                    (the deterministic overlap fallback for a judge)
  refusal_rate      share of unanswerable questions correctly refused
  overclaim_rate    share of unanswerable questions answered anyway (the costly error)

Optional second opinion

  --judge llm adds a model judgement per answer. It needs GEMINI_API_KEY and is off by
  default, so the deterministic numbers never depend on a network call or a model
  version. A model judge is not a substitute for citation support: it can be wrong in
  both directions, which is why the deterministic columns stay the reported ones.

Files written (--out, default the current directory)
  answer_results.csv        the table, one row
  answer_per_question.csv   one row per question, including every unsupported claim
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for p in (str(HERE), str(REPO_ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

import answer_metrics                                    # noqa: E402
import baselines                                         # noqa: E402
import run_eval                                          # noqa: E402


def gold_text(docs: dict, row: dict) -> str:
    """The labelled page's text, for the overlap fallback."""
    doc_id = None
    for d in docs.values():
        hay = f"{d.id} {d.title}".lower()
        if row.get("doc", "").lower() and row["doc"].lower() in hay:
            doc_id = d.id
            break
    if doc_id is None:
        return ""
    pages = docs[doc_id].pages
    return " ".join(pages[p] for p in sorted(row.get("_pages", set())) if p in pages)


def llm_judge(answer: dict, gold: str) -> dict:
    """Optional model judgement. Returns {'correct': bool, 'reason': str}."""
    from app import llm
    passages = "\n\n".join(f"[{i}] {p['text']}" for i, p in enumerate(answer.get("passages") or [], 1))
    steps = "\n".join(f"- {c['title']}: {c['why']}" for c in answer.get("causes") or [])
    steps += "\n".join(f"- {c['step']}" for c in answer.get("checks") or [])
    raw = llm._call(
        'You grade a technician answer against a reference page. Reply with JSON only: '
        '{"correct": true|false, "reason": "one short sentence"}. correct is true only if '
        'every step in the answer is supported by the reference page and none contradicts it.',
        f"Reference page:\n{gold[:3000]}\n\nAnswer:\n{steps}\n\n{passages}"[:6000],
    )
    try:
        data = json.loads(raw.strip().strip("`").replace("json\n", "", 1))
        return {"correct": bool(data.get("correct")), "reason": str(data.get("reason", ""))[:200]}
    except (json.JSONDecodeError, AttributeError):
        return {"correct": None, "reason": "judge reply unreadable"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docs", required=True, help="folder of .md/.pdf manuals")
    ap.add_argument("--labels", required=True, help="labelled question CSV")
    ap.add_argument("--system", default="mm_bm25",
                    help=f"retriever to evaluate, one of {','.join(baselines.SYSTEMS)} (default mm_bm25: the deployed system)")
    ap.add_argument("--threshold", type=float, default=None,
                    help="override the configured abstention threshold for this run")
    ap.add_argument("--coverage-gate", type=float, default=None,
                    help="override the query-coverage gate (0 disables it)")
    ap.add_argument("--k", type=int, default=10, help="retrieval depth (default 10)")
    ap.add_argument("--overlap", type=float, default=0.5,
                    help="share of the gold page's content words the answer must mention (default 0.5)")
    ap.add_argument("--judge", choices=("overlap", "llm"), default="overlap",
                    help="answer-correctness judge; 'llm' needs GEMINI_API_KEY (default overlap)")
    ap.add_argument("--out", default=".", help="folder for the CSV files")
    ap.add_argument("--repo-root", default=str(REPO_ROOT), help="repo root holding backend/app")
    args = ap.parse_args(argv)

    docs_dir = Path(args.docs)
    if not docs_dir.is_absolute():
        docs_dir = (Path.cwd() / docs_dir).resolve()

    rows = run_eval.load_labels(Path(args.labels))
    chunks, docs = baselines.load_chunks(docs_dir, Path(args.repo_root))
    chunks_by_id = {c.chunk_id: c for c in chunks}
    systems = baselines.build_systems([args.system], chunks)
    if args.system not in systems:
        raise SystemExit(f"Could not build system {args.system!r}.")
    system = systems[args.system]

    from app.answer import build_answer
    from app import config

    threshold = args.threshold if args.threshold is not None else config.min_score(args.system)
    gate = args.coverage_gate if args.coverage_gate is not None else config.coverage_gate()

    print(f"documents {len(docs)} | chunks {len(chunks)} | questions {len(rows)} "
          f"({sum(r['expect'] == 'answer' for r in rows)} answer, "
          f"{sum(r['expect'] == 'refuse' for r in rows)} refuse)")
    print(f"system {args.system} | threshold {threshold} | coverage gate {gate} | judge {args.judge}\n")

    per_question = []
    for row in rows:
        hits = system.search(row["question"], k=args.k)
        answer = build_answer(hits, docs, args.system, row["question"],
                              threshold=threshold, coverage_gate=gate)
        gold = gold_text(docs, row)
        facts = answer_metrics.evaluate_answer_row(answer, row, chunks_by_id, gold,
                                                   overlap_threshold=args.overlap)
        facts.update({"question": row["question"], "doc": row.get("doc", ""), "pages": row.get("pages", ""),
                      "top_score": round(float(hits[0][1]), 4) if hits else 0.0,
                      "cited": " | ".join(f"{s['doc_id']} p{s['page']}" for s in answer.get("sources") or [])})
        if args.judge == "llm" and row["expect"] == "answer" and answer.get("status") != "no_evidence":
            verdict = llm_judge(answer, gold)
            facts["judge_correct"] = verdict["correct"]
            facts["judge_reason"] = verdict["reason"]
        per_question.append(facts)

    summary = answer_metrics.summarise(per_question)
    def pct(v):
        return "n/a" if v != v else f"{100 * v:.0f}%"

    print(f"{'answer accuracy':<20} {pct(summary['answer_accuracy'])}  "
          f"(right page + every claim traceable, over {summary['n_answer']} answer rows)")
    print(f"{'page correct':<20} {pct(summary['page_correct'])}")
    print(f"{'citation support':<20} {pct(summary['citation_support'])}  "
          f"({summary['answer_items'] - summary['unsupported_claims']}/{summary['answer_items']} items traceable, "
          f"{summary['unsupported_claims']} unsupported)")
    print(f"{'covers gold page':<20} {pct(summary['covers_page'])}  "
          f"(mean evidence recall {summary['mean_evidence_recall']:.3f})"
          if summary["mean_evidence_recall"] == summary["mean_evidence_recall"] else
          f"{'covers gold page':<20} n/a")
    print(f"{'refusal rate':<20} {pct(summary['refusal_rate'])}  ({summary['n_refuse']} unanswerable rows)")
    print(f"{'overclaim rate':<20} {pct(summary['overclaim_rate'])}  (answered anyway)")
    print(f"{'refused answerable':<20} {summary['refused_but_answerable']}")

    unsupported = [(r["question"], u) for r in per_question for u in r["unsupported"]]
    if unsupported:
        print(f"\nUnsupported claims ({len(unsupported)}), first 5:")
        for question, item in unsupported[:5]:
            print(f"  - {question}\n      {item['kind']}: {item['text'][:100]!r}\n      {item['reason']}")
    misses = [r for r in per_question if r["expect"] == "answer" and not r["answer_correct"]]
    if misses:
        print(f"\nAnswer rows that were not correct ({len(misses)}):")
        for r in misses[:10]:
            print(f"  - {r['question']}\n      status={r['status']} reason={r['reason_code']} "
                  f"page_correct={r['page_correct']} cited: {r['cited'] or '-'}")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    fields = ["question", "expect", "status", "reason_code", "page_correct", "citation_total",
              "citation_supported", "evidence_recall", "covers_page", "answer_correct",
              "refused", "overclaim", "top_score", "doc", "pages", "cited"]
    with open(out_dir / "answer_per_question.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for row in per_question:
            w.writerow(row)
    with open(out_dir / "answer_results.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["system", "threshold"] + list(summary))
        w.writeheader()
        w.writerow({"system": args.system, "threshold": threshold, **summary})
    print(f"\nwrote {out_dir / 'answer_results.csv'}")
    print(f"wrote {out_dir / 'answer_per_question.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
