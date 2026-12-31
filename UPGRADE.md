# UPGRADE: the twenty fixes, the file that makes each one, and the command that proves it

This package is a drop-in replacement for the earlier partial upgrade zip. It covers eighteen of the
twenty items: items 13 (container, single command) and 14 (CI) were dropped at Ritagya's request, and
nothing in this package implements or claims either of them. The numbering of the other eighteen is
unchanged, so the numbers still match the list she was given.

It keeps everything from the earlier zip that still worked (the three synthetic manuals, the
38-question labelled set, the BM25/dense/hybrid baselines, the risk-coverage and threshold-transfer
metrics, the label-set builder and the metrics self-checks), and adds the answer-level evaluation, the
error analysis, the API tests, the retrieval-decision log and the configuration file.

Nothing here is committed, pushed or opened against `ritagya-singh/maintenance_mate`. The package only
writes files into the working tree you point it at.

## 1. Apply it

```bash
git clone https://github.com/ritagya-singh/maintenance_mate
cd maintenance_mate
bash /path/to/maintenance-mate-complete-fixes/apply.sh .
cd backend
python -m pip install -r requirements.txt -r requirements-dev.txt -r requirements-eval.txt
```

`apply.sh` prints every file it will add or replace before it writes anything, and refuses to run if
the target is not a Maintenance Mate clone. The earlier `backend/patches/0001-eval-hooks.patch` is
superseded: the three changes it made (a sweepable threshold, a switchable coverage bonus, a clear
loader error) are now part of the files themselves, because `app/answer.py` and `app/main.py` changed
enough that a patch would no longer be the smaller diff. There is no patch to apply and no order to
get wrong.

## 2. The twenty items

Run every command from `backend/` unless it says otherwise.

### Broken

| # | what was wrong | the fix | file(s) | verify |
|---|---|---|---|---|
| 1 | `data/manuals/` is not in the repo, so the app and `eval.py` both fail on a clean clone | ships the three synthetic manuals plus a folder README; the loader now raises `ManualsError` with the folder path, the `MANUALS_DIR` fix and where to get samples, and the service prints that message and exits instead of a traceback | `backend/data/manuals/*.md`, `backend/data/manuals/README.md`, `backend/app/docs.py`, `backend/app/main.py` | `ls data/manuals` (3 manuals + README); `python -m pytest -q tests/test_docs.py`; `MANUALS_DIR=/tmp/nope python -c "import app.main"` (prints the fix, no traceback, exit 1) |
| 2 | four tests fail on a fresh clone | `backend/conftest.py` puts `backend/` on `sys.path`, points `MANUALS_DIR` at the pinned sample corpus in `eval/fixtures/manuals` and sends the decision log to a temp file; the suite needs no environment variables and does not change when real manuals are added to `data/manuals` | `backend/conftest.py`, `backend/tests/conftest.py`, `backend/tests/*` | `python -m pytest -q` |

### Claims

| # | what was wrong | the fix | file(s) | verify |
|---|---|---|---|---|
| 3 | README listed "an automatic evaluation script" under Not built while `eval.py` exists | the Not built list no longer claims it; it says the evaluation is built and names both scripts | `README.md` (section 12) | `grep -n "automatic evaluation script" README.md` prints nothing |
| 4 | the 42-question, 67 percent hit-rate claim cannot be reproduced | withdrawn in a dedicated section, replaced by the shipped 38-question labelled set and by the exact command that produces the number, with `HIT_RATE_AT_5 = __%` as the placeholder for her own run | `README.md` (sections 6.1 and 13), `backend/eval/labels.csv` | `python eval/run_eval.py --docs data/manuals --labels eval/labels.csv` |
| 5 | "four manuals" in several places | three everywhere: corpus text, tables, appendix, folder README | `README.md`, `backend/data/manuals/README.md` | `grep -rin "four manuals" README.md backend/app backend/data` prints nothing |
| 6 | README did not say the manuals are synthetic sample documents | says it plainly in section 5, in section 8 (limitation 1), in section 11 and in the manuals folder README, and says real manuals can be dropped in | `README.md`, `backend/data/manuals/README.md` | `grep -n "synthetic sample" README.md backend/data/manuals/README.md` |

### Evidence

| # | what was wrong | the fix | file(s) | verify |
|---|---|---|---|---|
| 7 | baselines existed only in the partial zip | BM25, dense and hybrid kept and verified end to end, plus `mm_bm25` (the deployed retriever) on the same questions | `backend/eval/baselines.py`, `backend/eval/run_eval.py` | `python eval/run_eval.py --docs data/manuals --labels eval/labels.csv` (four rows) |
| 8 | abstention measurement existed only in the partial zip | AUROC, risk-coverage, AURC, risk at fixed coverage and threshold transfer kept and verified | `backend/eval/metrics.py`, `backend/eval/run_eval.py` | same command, columns AUROC / AURC / risk@80% / t* / cov / risk |
| 9 | no answer-level evaluation | new: citation support (every item must be a verbatim substring of the chunk it cites), page correctness, strict answer accuracy, a deterministic overlap judge, and an optional LLM judge that is off by default; the metric is defined in the module docstring and tested | `backend/eval/answer_metrics.py`, `backend/eval/answer_eval.py`, `backend/tests/test_answer_metrics.py` | `python eval/answer_eval.py --docs data/manuals --labels eval/labels.csv`; `python -m pytest -q tests/test_answer_metrics.py` |
| 10 | no error analysis | new: classifies every question into one of eight categories (label error, answered unanswerable, refused but answerable, same-manual wrong page, cross-manual confusion, lexical gap, not retrieved, hit), prints counts and examples, writes a CSV; README section 7 has the write-up template | `backend/eval/error_analysis.py`, `backend/tests/test_error_analysis.py`, `README.md` (section 7) | `python eval/error_analysis.py --per-question per_question.csv --labels eval/labels.csv --docs data/manuals` |
| 11 | no results table | two tables of placeholders, each with the exact command above it: retrieval and abstention (6.1), answer level (6.2) | `README.md` (section 6) | `grep -n "__.___" README.md` |
| 12 | no limitations section | eight limitations, the first three specific and honest: the corpus is synthetic, the question set is small, page granularity is coarse; plus one score and one threshold, a generous answer builder, best-effort PDF typing, no generation evaluation, single domain | `README.md` (section 8) | `sed -n '/## 8. Limitations/,/## 9/p' README.md` |

### Engineering

| # | what was wrong | the fix | file(s) | verify |
|---|---|---|---|---|
| 13 | no container, no single command | **dropped at Ritagya's request, not fixed.** No `Dockerfile`, no `docker-compose.yml`, no `Makefile` and no deployment test ship in this package, and the README no longer describes a container | none | none |
| 14 | no CI | **dropped at Ritagya's request, not fixed.** No `.github/workflows/` ships in this package and the README no longer mentions GitHub Actions; run the commands in section 9 of the README by hand instead | none | none |
| 15 | no API-level tests | `tests/test_api.py` covers `/api/search` (ranked hits, scores, the gate that refused, validation, machine preference), `/api/ask` (answered, refused, machine-scoped, logged), `/api/health`, guides, pages, machines, reports, feedback, conversations, history, plus the PDF path and the mocked LLM layer | `backend/tests/test_api.py` | `python -m pytest -q tests/test_api.py` |
| 16 | no way to debug a bad answer afterwards | one JSON line per `/api/ask`: question, every retrieved chunk id with document, page, kind and score, the threshold, the decision, the reason code, item counts, latency and a `trace_id` that is also returned in the answer; path and on/off in config | `backend/app/trace.py`, `backend/app/main.py`, `backend/tests/test_trace.py` | `python -m pytest -q tests/test_trace.py`; live: `curl -s -X POST localhost:8000/api/ask -H 'Content-Type: application/json' -d '{"question":"compressor will not unload"}' >/dev/null && tail -1 logs/retrieval.jsonl` |

### Design

| # | what was wrong | the fix | file(s) | verify |
|---|---|---|---|---|
| 17 | dense and hybrid risked reading as the only path | the service default stays lexical; the README states that `dense` and `hybrid` are compared baselines, and `run_eval.py --systems bm25,mm_bm25` measures the lexical pair alone | `README.md` (section 4.2), `backend/app/retrieval.py`, `backend/eval/run_eval.py` | `python eval/run_eval.py --docs data/manuals --labels eval/labels.csv --systems bm25,mm_bm25` |
| 18 | PDF chunking was inconsistent with markdown | PDFs now keep page numbers and get section typing attempted from short heading lines, with the heading carried onto the passage; untyped pages are shown verbatim; the README states why it degrades and what the effect is, and a script measures the effect | `backend/app/docs.py`, `backend/eval/pdf_parity.py`, `README.md` (section 4.1) | `python eval/pdf_parity.py --manual data/manuals/MAN-CMP-01.md` (identical 20 chunks and kind counts on a clean export); `python -m pytest -q tests/test_docs.py` |
| 19 | the threshold was hardcoded in `answer.py` | `backend/config.json` holds one cutoff per retriever, the coverage gate, the depth, the manuals folder and the log path; environment variables override it; `config.describe()` prints the effective values | `backend/config.json`, `backend/app/config.py`, `backend/app/answer.py`, `backend/app/main.py` | `python -c "from app import config; print(config.describe())"`; `MIN_SCORE_BM25=4.5 python -c "from app import config; print(config.min_score('bm25'))"` prints 4.5 |
| 20 | no explicit no-answer path | seven reason codes, returned in the API answer, in `/api/search` and in the log: `answered`, `partial`, `no_documents`, `no_hits`, `below_threshold`, `low_query_coverage`, `no_answerable_sections`; the README table says what each one means and what to do | `backend/app/answer.py`, `README.md` (section 4.3), `backend/tests/test_answer.py` | `python -m pytest -q tests/test_answer.py`; live: `curl -s "localhost:8000/api/search?q=chocolate+cake" \| python -m json.tool` |

## 3. Files in this package

```
README.md                                   replace the existing README.md
UPGRADE.md                                  this file
apply.sh                                    copies the package into a clone
MANIFEST.txt                                every file, with its path in the repository
backend/config.json                         thresholds and paths
backend/requirements.txt                    unchanged dependencies
backend/requirements-dev.txt                test extras (pytest, httpx, reportlab)
backend/requirements-eval.txt               eval extras (numpy, fastembed)
backend/conftest.py                         test bootstrap: sys.path, corpus, log path
backend/app/config.py                       settings in one place
backend/app/trace.py                        the retrieval-decision log
backend/app/answer.py                       answer builder, reason codes, configurable threshold
backend/app/docs.py                         loader errors, PDF section typing, folder README skip
backend/app/retrieval.py                    BM25 with the coverage bonus switch
backend/app/main.py                         import-time corpus check, /api/search, logging
backend/app/db.py                           MM_DB override
backend/data/manuals/*.md                   the three synthetic manuals
backend/data/manuals/README.md              format, and how to replace them
backend/data/seed.json                      machines and incidents pointed at the shipped manuals
backend/eval/labels.csv                     the 38-question labelled set
backend/eval/fixtures/                      the same manuals and label set, for the smoke run
backend/eval/baselines.py                   bm25, dense, hybrid, mm_bm25
backend/eval/metrics.py                     recall, MRR, AUROC, risk-coverage, AURC, transfer
backend/eval/answer_metrics.py              citation support, page correctness, overlap judge
backend/eval/answer_eval.py                 answer-level evaluation command
backend/eval/error_analysis.py              miss classification and counts
backend/eval/run_eval.py                    retrieval and abstention table
backend/eval/make_label_set.py              build and check a label set
backend/eval/test_metrics.py                metric self-checks, runnable without pytest
backend/eval/pdf_parity.py                  does PDF chunking match markdown chunking
backend/eval.py                             the original single-file script, updated for config and reason codes
backend/eval_questions.example.csv          six questions on the shipped corpus
backend/tests/                              the test suite (see item 15)
verification/                               the raw output of the end-to-end run, kept as evidence
```

## 4. What is not fixed, and what could not be verified here

* **Items 13 and 14 are open, not solved.** There is still no container and still no CI. The repository
  is run the manual way described in section 9 of the README: two terminals, `uvicorn` and `npm run
  dev`. Nothing in the README claims otherwise.
* **The dense baseline needs a model download.** `fastembed` pulls `all-MiniLM-L6-v2` (about 90 MB) on
  first use. It ran here; on a machine with no Hugging Face access `run_eval.py` skips `dense` and
  `hybrid` with a message and still reports `bm25` and `mm_bm25`.
* **The hybrid threshold in `config.json` is provisional.** 0.02 is a guess for reciprocal-rank-fusion
  scores and it is too low: the Appendix A run shows `hybrid` answering 9 unanswerable questions. The
  decision columns are authoritative for `mm_bm25` (the deployed system). Use the risk-coverage output
  to set a real value before deploying a dense or hybrid retriever.
* **The answer builder was not redesigned.** It still keeps every cause scoring above 40 percent of
  the top hit, which can pull a related cause from another manual into the answer. That behaviour is
  pre-existing and deliberate (related causes are often useful); the new evaluation counts those items
  as `cross_document_items` instead of hiding them. Changing it is a product decision, not a bug fix.
* **Her own manuals and questions are still hers to supply.** The 38-question set covers the synthetic
  corpus. Running the harness on her real manuals is what fills the README tables. The repository's
  `backend/data/manuals/` now also holds her four real PDFs, so the test suite and the Appendix A run
  read the pinned samples in `backend/eval/fixtures/manuals` instead: without that, adding a real
  manual would change what the tests assert and shift the appendix numbers.
