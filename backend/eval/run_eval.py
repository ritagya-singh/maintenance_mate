"""One command, one row per retrieval system.

    cd backend
    python eval/run_eval.py --docs eval/fixtures/manuals --labels eval/fixtures/labels.csv

On your own manuals:

    python eval/run_eval.py --docs data/manuals --labels eval/labels.csv

What it prints
--------------
A table with one row per system: recall@1/3/5, MRR, the abstention AUROC, the
area under the risk-coverage curve, the error rate at 80 percent coverage, and a
threshold-transfer result. The last three columns are the research part:

  t*         the score threshold picked on the calibration half so that the
             measured error rate there stays at or below --target-risk
  cov        share of the test half the system still answers with that threshold
  risk       error rate on the answers it gave

If `risk` on the test half is much worse than `--target-risk`, the threshold did
not transfer, which is the honest result to report.

Files written
-------------
results.csv        one row per system (the table)
per_question.csv   one row per system per question: rank, score, the answer builder's
                   decision and reason code, and the top three retrieved pages

No LLM is called. Nothing is uploaded.
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent          # backend/eval -> backend -> repo root
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import baselines                                        # noqa: E402
import metrics                                           # noqa: E402


# ---------------------------------------------------------------- labels -----

def parse_pages(text: str) -> set[int]:
    """'3' or '3,4' or '3-5' -> {3} / {3,4} / {3,4,5}. Empty text -> empty set."""
    pages: set[int] = set()
    for part in str(text).replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(part))
    return pages


def load_labels(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"No label file at {path}. See eval/make_label_set.py for the schema.")
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise SystemExit(f"{path} is empty.")
    delim = max([",", ";", "\t"], key=lambda d: lines[0].count(d))
    reader = csv.DictReader(lines, delimiter=delim)
    need = {"question", "expect", "doc", "pages"}
    header = {h.strip().lower() for h in (reader.fieldnames or [])}
    if not need <= header:
        raise SystemExit(f"The first line must contain question,expect,doc,pages.\n"
                         f"Found: {lines[0][:160]!r}\n"
                         f"Run: python eval/make_label_set.py --check {path}")
    rows = []
    for n, raw_row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
        expect = row.get("expect", "").lower()
        if expect not in ("answer", "refuse"):
            raise SystemExit(f"Line {n}: expect must be 'answer' or 'refuse', got {expect!r}.")
        if expect == "answer" and not row.get("pages"):
            raise SystemExit(f"Line {n}: an 'answer' row needs a page, e.g. 3 or 3,4.")
        row["expect"] = expect
        row["_pages"] = parse_pages(row.get("pages", ""))
        rows.append(row)
    if not rows:
        raise SystemExit(f"No rows in {path}.")
    return rows


# ------------------------------------------------------------------ eval -----

def first_relevant_rank(hits: list[tuple], doc: str, pages: set[int]) -> int | None:
    """1-based rank of the first hit whose document and page both match."""
    for i, (chunk, _score) in enumerate(hits, start=1):
        hay = f"{chunk.doc_id} {chunk.doc_title}".lower()
        if doc.lower() in hay and chunk.page in pages:
            return i
    return None


def top1_is_relevant(hits: list[tuple], doc: str, pages: set[int]) -> bool:
    return bool(hits) and first_relevant_rank(hits[:1], doc, pages) == 1


def stratified_split(rows: list[dict], calib_frac: float, seed: int) -> tuple[list[int], list[int]]:
    """Split indices so each expect group keeps the same proportion in both halves."""
    rng = random.Random(seed)
    calib, test = [], []
    for group in ("answer", "refuse"):
        idx = [i for i, r in enumerate(rows) if r["expect"] == group]
        rng.shuffle(idx)
        cut = max(1, int(round(calib_frac * len(idx)))) if len(idx) > 1 else len(idx)
        calib += idx[:cut]
        test += idx[cut:]
    if not test:                     # tiny label sets: fall back to one shared split
        calib, test = list(range(len(rows))), list(range(len(rows)))
    return sorted(calib), sorted(test)


def run_system(system, rows: list[dict], k: int, docs: dict | None = None,
               decisions: bool = True) -> list[dict]:
    """Rank every question, and (by default) run the real answer builder on the hits.

    Recording the decision and its reason code is what lets error_analysis.py tell a
    ranking miss ("wrong page ranked first") from a threshold miss ("right page, but
    the system refused it"). The decision columns are the deployed system's for
    mm_bm25; for the other baselines they use that baseline's configured threshold and
    are indicative only.
    """
    per_question = []
    for row in rows:
        hits = system.search(row["question"], k=k)
        decision, reason_code = "", ""
        if decisions and docs is not None:
            from app.answer import build_answer
            answer = build_answer(hits, docs, system.name, row["question"])
            decision, reason_code = answer["status"], answer["reason_code"]
        if row["expect"] == "answer":
            rank = first_relevant_rank(hits, row["doc"], row["_pages"])
            correct = rank == 1
        else:
            rank, correct = None, False        # a refuse question is never "answered right"
        per_question.append({
            "system": system.name,
            "question": row["question"],
            "expect": row["expect"],
            "rank": rank if rank is not None else "",
            "score": round(hits[0][1], 4) if hits else 0.0,
            "top1_correct": correct,
            "answerable": row["expect"] == "answer",
            "top3": " | ".join(f"{c.doc_id} p{c.page}" for c, _ in hits[:3]),
            "decision": decision,
            "reason_code": reason_code,
        })
    return per_question


def summarise(per_question: list[dict], calib: list[int], test: list[int],
              target_risk: float) -> dict:
    ans = [p for p in per_question if p["expect"] == "answer"]
    ranks = [p["rank"] if p["rank"] != "" else None for p in ans]
    scores = [p["score"] for p in per_question]
    answerable = [p["answerable"] for p in per_question]
    correct = [p["top1_correct"] for p in per_question]

    out = metrics.rank_summary(ranks, ks=(1, 3, 5))
    out.update(metrics.evaluate_abstention(scores, answerable, correct))

    # threshold transfer: fit on calibration rows, apply unchanged to the test rows
    c_scores = [scores[i] for i in calib]
    c_correct = [correct[i] for i in calib]
    t = metrics.threshold_at_risk(c_scores, c_correct, target_risk)
    t_scores = [scores[i] for i in test]
    t_correct = [correct[i] for i in test]
    answered = [(s, c) for s, c in zip(t_scores, t_correct) if s >= t]
    out["t_star"] = t
    out["test_coverage"] = len(answered) / len(t_scores) if t_scores else float("nan")
    out["test_risk"] = (sum(1 for _s, c in answered if not c) / len(answered)) if answered else float("nan")
    out["n_answer"] = len(ans)
    out["n_refuse"] = len(per_question) - len(ans)
    return out


# ----------------------------------------------------------------- print -----

COLS = [
    ("recall@1", "R@1", "{:.3f}"),
    ("recall@3", "R@3", "{:.3f}"),
    ("recall@5", "R@5", "{:.3f}"),
    ("mrr", "MRR", "{:.3f}"),
    ("auroc", "AUROC", "{:.3f}"),
    ("aurc", "AURC", "{:.3f}"),
    ("risk@cov80", "risk@80%", "{:.3f}"),
    ("t_star", "t*", "{:.3f}"),
    ("test_coverage", "cov", "{:.2f}"),
    ("test_risk", "risk", "{:.3f}"),
]


def print_table(summaries: dict, n_docs: int, n_chunks: int, target_risk: float,
                calib_n: int, test_n: int) -> None:
    name_w = max(len("system"), *(len(n) for n in summaries))
    head = "system".ljust(name_w) + "".join(f"  {label:>8}" for _, label, _ in COLS)
    print()
    print(f"documents {n_docs} | chunks {n_chunks} | questions {calib_n + test_n} "
          f"(calibration {calib_n}, test {test_n}) | target risk {target_risk:.2f}")
    print()
    print(head)
    print("-" * len(head))
    for name, s in summaries.items():
        line = name.ljust(name_w)
        for key, _label, fmt in COLS:
            v = s.get(key, float("nan"))
            line += "  " + (fmt.format(v) if v == v else "   n/a").rjust(8)
        print(line)
    print("-" * len(head))
    print("R@k      recall of the correct page in the top k answer questions")
    print("AUROC    does the top-1 score separate answerable from unanswerable questions")
    print("AURC     area under the risk-coverage curve, lower is better")
    print("risk@80% error rate when the system answers its most confident 80 percent")
    print("t*/cov/risk  threshold fitted on the calibration half, then applied unchanged "
          "to the test half")
    print()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docs", required=True, help="folder of .md/.pdf manuals")
    ap.add_argument("--labels", required=True, help="labelled question CSV")
    ap.add_argument("--systems", default="bm25,dense,hybrid,mm_bm25",
                    help=f"comma separated, any of {','.join(baselines.SYSTEMS)}")
    ap.add_argument("--k", type=int, default=10, help="retrieval depth (default 10)")
    ap.add_argument("--model", default=baselines.DEFAULT_EMBED_MODEL, help="sentence embedding model")
    ap.add_argument("--calib-frac", type=float, default=0.5, help="share of questions used to fit the threshold")
    ap.add_argument("--seed", type=int, default=0, help="split seed, so a run is repeatable")
    ap.add_argument("--target-risk", type=float, default=0.10,
                    help="error rate the calibration half must stay under (default 0.10)")
    ap.add_argument("--no-decisions", action="store_true",
                    help="skip running the answer builder; per_question.csv then has no decision column")
    ap.add_argument("--out", default=".", help="folder for results.csv and per_question.csv")
    ap.add_argument("--repo-root", default=str(REPO_ROOT), help="repo root holding backend/app")
    args = ap.parse_args(argv)

    docs_dir = Path(args.docs)
    if not docs_dir.is_absolute():
        docs_dir = (Path.cwd() / docs_dir).resolve()

    rows = load_labels(Path(args.labels))
    chunks, docs = baselines.load_chunks(docs_dir, Path(args.repo_root))
    print(f"loaded {len(docs)} manuals, {len(chunks)} chunks from {docs_dir}")
    print(f"loaded {len(rows)} questions ({sum(r['expect'] == 'answer' for r in rows)} answer, "
          f"{sum(r['expect'] == 'refuse' for r in rows)} refuse)")

    names = [n.strip() for n in args.systems.split(",") if n.strip()]
    systems = baselines.build_systems(names, chunks, model_name=args.model)

    calib, test = stratified_split(rows, args.calib_frac, args.seed)
    summaries, all_pq = {}, []
    for name, system in systems.items():
        if getattr(system, "backend", None):
            print(f"running {name} ({system.backend}) ...")
        else:
            print(f"running {name} ...")
        pq = run_system(system, rows, k=args.k, docs=docs, decisions=not args.no_decisions)
        all_pq += pq
        summaries[name] = summarise(pq, calib, test, args.target_risk)

    print_table(summaries, len(docs), len(chunks), args.target_risk, len(calib), len(test))

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    fields = ["system"] + [label for _k, label, _f in COLS] + ["n_answer", "n_refuse"]
    keys = ["system"] + [k for k, _l, _f in COLS] + ["n_answer", "n_refuse"]
    with open(out_dir / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for name, s in summaries.items():
            w.writerow([name] + [round(s.get(k, float("nan")), 4) if s.get(k, float("nan")) == s.get(k, float("nan")) else "" for k in keys[1:]])
    with open(out_dir / "per_question.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(all_pq[0].keys()))
        w.writeheader()
        w.writerows(all_pq)
    print(f"wrote {out_dir / 'results.csv'}")
    print(f"wrote {out_dir / 'per_question.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
