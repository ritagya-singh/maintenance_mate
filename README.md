# Maintenance Mate: source-grounded troubleshooting with a measured abstention policy

Maintenance Mate answers a factory technician's question from a maintenance manual and cites the
page it came from. This repository is both the working service and the evaluation harness behind it:
retrieval over page-level chunks of the manuals, an answer assembled only from retrieved passages,
and a measurement of how often the right page is retrieved and how well the system knows when it has
no evidence.

The service runs today. The numbers in the results tables are placeholders until you run the harness
on your own manuals. The only measured results in this README are in Appendix A, and they were
produced on the three synthetic sample manuals that ship with the repository, not on real ones.

---

## 1. Problem

A technician standing at a machine asks a short, badly worded question ("pump sounds like it is
pumping gravel"). The system has to return the passage that answers it, from the right manual and the
right page, and it has to say nothing when the manuals do not cover the question. A confident wrong
answer about a machine is worse than no answer, because a technician will act on it.

So there are two questions, and they are separate:

* **Retrieval.** Is the correct page in the top *k* passages, and how high does it rank?
* **Abstention.** Can the system tell, from the evidence it retrieved, whether it should answer at all?

Most RAG demos report only the first, on questions the retriever was already good at. This repository
measures both, on the same questions, with a threshold fitted on one half of the question set and
applied unchanged to the other half. It then measures the answer itself: whether every claim in it
traces to the page it cites.

## 2. Why it matters

Industrial documentation is long, structured and safety-critical, and the person reading the answer is
often holding a tool. Two failure modes matter:

* A wrong page means a wrong procedure. The answer is copied from the manual, so the citation is the
  only thing standing between the technician and the wrong instruction.
* A refusal on a question the manual does answer sends the technician to a supervisor for something
  already documented, which is how these tools get abandoned.

Those two pull against each other. That trade-off is the thing worth measuring, and it is what the
risk-coverage curve reports.

## 3. Related work

1. Robertson, S. and Zaragoza, H. **The Probabilistic Relevance Framework: BM25 and Beyond.**
   *Foundations and Trends in Information Retrieval* 3(4):333-389, 2009.
   [doi:10.1561/1500000019](https://doi.org/10.1561/1500000019). The lexical baseline used here, and
   the reason a keyword retriever is hard to beat on short technical queries.
2. Reimers, N. and Gurevych, I. **Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks.**
   EMNLP-IJCNLP 2019. [arXiv:1908.10084](https://arxiv.org/abs/1908.10084). The dense baseline:
   `all-MiniLM-L6-v2` is a distilled Sentence-BERT model small enough to embed a few hundred pages on
   a CPU in seconds.
3. Cormack, G. V., Clarke, C. L. A. and Buettcher, S. **Reciprocal Rank Fusion outperforms Condorcet
   and individual rank learning methods.** SIGIR 2009, pp. 758-759.
   [doi:10.1145/1571941.1572114](https://doi.org/10.1145/1571941.1572114). The hybrid here, chosen
   because RRF needs no score normalisation and BM25 scores and cosine similarities are not on the
   same scale.
4. Kamath, A., Jia, R. and Liang, P. **Selective Question Answering under Domain Shift.** ACL 2020,
   pp. 5684-5696. [aclanthology.org/2020.acl-main.503](https://aclanthology.org/2020.acl-main.503/).
   The closest prior work to the abstention question here: a calibrator trained to predict when the
   model errs, evaluated on in-domain and out-of-domain questions mixed together, and the finding
   that model probabilities alone are badly overconfident under shift. This repository asks a
   narrower version of that question, using only the retriever's own score, because the deployed
   system has to abstain before it spends an LLM call.
5. Peng, X., Choubey, P. K., Xiong, C. and Wu, C.-S. **Unanswerability Evaluation for Retrieval
   Augmented Generation.** ACL 2025, pp. 8452-8472.
   [aclanthology.org/2025.acl-long.415](https://aclanthology.org/2025.acl-long.415). Argues that RAG
   evaluation that looks only at answerable queries hides the rejection behaviour, and shows that no
   single RAG configuration wins on both answerable and unanswerable requests across knowledge bases.
   The evaluation in section 4.5 is a small, single-domain instance of that argument.

The risk-coverage curve itself follows Geifman, Y. and El-Yaniv, R. **Selective Classification for
Deep Neural Networks.** NeurIPS 2017. [arXiv:1705.08500](https://arxiv.org/abs/1705.08500).

## 4. Method

### 4.1 Chunking, and where PDFs differ

`app/docs.py` parses each `.md` manual into page-level chunks and keeps the section heading, so a
chunk knows its document, its page and whether it holds causes, inspection steps, safety lines or
escalation criteria. The chunk is the unit of retrieval and of citation, so retrieval quality is
measured at the same granularity the technician sees.

PDFs get the same treatment as far as the format allows:

* every chunk keeps its **page number**, so a citation is exact;
* section typing is **attempted** from short lines that begin with one of the four heading phrases
  (`Possible causes`, `Inspection steps`, `Safety`, `When to stop and escalate`), and the heading
  above a passage is carried onto the chunk;
* a passage with no heading above it is typed `note` and is shown to the technician **verbatim**
  under "Relevant passages from your documents", instead of being split into causes and steps.

Why it degrades: a PDF has no structure, only positioned text. pypdf returns lines, and a heading is
recoverable only when the export put it on its own short line. Scanned pages, two-column layouts,
headings glued to body text, and table-heavy pages do not produce that, so those pages fall back to
verbatim passages.

What the effect is, measured rather than assumed (`python eval/pdf_parity.py --manual
eval/fixtures/manuals/MAN-CMP-01.md`): a clean digital export of the compressor manual produces **the
same 20 chunks with the same kind counts as the markdown** (8 check, 7 cause, 3 escalate, 2 safety),
and every page number is preserved. When the headings are not recoverable, the page's chunks are typed `note`:
the causes and checks lists for that page stay empty and the text is shown as passages, so the answer
is less structured but never mis-cited. For an existing PDF, `python eval/pdf_parity.py --pdf
yourfile.pdf` prints the share of chunks that got section-typed and lists the pages that did not.

### 4.2 Retrievers

`eval/baselines.py`, one interface, `search(query, k)`:

| system    | what it is |
|-----------|------------|
| `bm25`    | Okapi BM25, k1 = 1.5, b = 0.75, lowercase tokens, stoplist, no stemming, no synonyms |
| `dense`   | `all-MiniLM-L6-v2` sentence embeddings, cosine similarity, CPU only |
| `hybrid`  | reciprocal rank fusion of the two above, k = 60 |
| `mm_bm25` | the service's own `app/retrieval.py` BM25Retriever, which adds synonym expansion and a coverage bonus |

`dense` and `hybrid` are **compared baselines, not the deployment path**. The service defaults to
`mm_bm25` because it needs no model download, no GPU and no network, and because a lexical retriever
is hard to beat on short technical queries. `RETRIEVER=embedding` switches the service to dense
retrieval, and the evaluation is what tells you whether that is worth it on your corpus: the
`dense` and `hybrid` rows exist to answer that question with your own questions, not to advertise a
default.

### 4.3 Answer building, the abstention threshold, and reason codes

`app/answer.py` copies causes, checks, safety lines and escalation criteria out of the retrieved
chunks and never generates text. It refuses when the evidence is too weak, and it says why:

| reason code | meaning | what to do about it |
|---|---|---|
| `answered` | evidence is strong, answer built | none |
| `partial` | top match only just above the threshold | answer shown with a "confirm this" warning |
| `no_documents` | no manuals loaded | fix the manuals folder (the startup message says how) |
| `no_hits` | no passage shares a word with the question | rephrase using the manual's wording |
| `below_threshold` | best passage scored under the threshold | re-tune with the risk-coverage curve, or add the manual |
| `low_query_coverage` | too few question words appear in the top passages | rephrase, or add synonyms to `app/retrieval.py` |
| `no_answerable_sections` | hits above the threshold held no cause, check or quotable passage | check the manual's `###` headings |

The threshold is **configuration, not code**: `backend/config.json` holds one cutoff per retriever
name (`retrieval.min_score`), the query-coverage gate, and the retrieval depth. Environment variables
override the file (`MIN_SCORE_BM25`, `MM_TOP_K`, `RETRIEVER`, `MANUALS_DIR`, `MM_RETRIEVAL_LOG`).
Print the effective values with:

```bash
cd backend && python -c "from app import config; print(config.describe())"
```

### 4.4 Retrieval-decision log

Every `/api/ask` writes one JSON line to `backend/logs/retrieval.jsonl` (path and on/off in
`config.json`): the question, every retrieved chunk id with its document, page, kind and score, the
threshold in force, the decision, the reason code, the number of causes/checks/passages/safety lines,
the latency, and a `trace_id` that is also returned in the answer. That is enough to answer the three
questions that come up when a technician says the answer was wrong: did retrieval find the right page,
did the threshold cut it, or did the answer builder drop it.

```bash
tail -f backend/logs/retrieval.jsonl | python -m json.tool --json-lines
```

`/api/search?q=...` returns the same retrieval facts without writing a conversation, which is the
quickest way to see why one question was refused.

### 4.5 What is measured

**Retrieval** (`eval/metrics.py`):

* **recall@k** and **MRR** over the answer rows, at page granularity: a hit requires the right
  document *and* the right page.
* **AUROC of the abstention score**, treating "the manuals can answer this" as the positive class.
  0.5 means the score carries no information.
* **Risk-coverage curve and AURC**: sweep the threshold, and for each coverage level measure the error
  rate on the questions still answered.
* **Threshold transfer**: fit the threshold on the calibration half so measured risk there stays at or
  below a target (default 10 percent), then apply that exact number to the test half.

**Answers** (`eval/answer_metrics.py`):

* **citation support**: every cause, check, safety line and passage in the answer must be a verbatim
  substring of the chunk it cites. A fabricated or mis-attributed claim fails, and the failing item is
  printed.
* **page_correct**: a cited source is the labelled document and page.
* **answer_accuracy**: strict. Did not refuse, right page, and every item traceable.
* **covers_page / evidence_recall**: share of the gold page's content words the answer actually
  mentions. This is the deterministic overlap judge, used as the fallback when no model is available.
  It catches the case where the right page is cited but the answer only quotes a neighbouring section.
* **refusal_rate / overclaim_rate** on the unanswerable rows.
* **cross_document_items**: answer items whose document differs from the top-ranked one. The answer
  builder keeps every cause scoring above 40 percent of the top hit, so a related manual can
  contribute a cause that is traceable but irrelevant to this machine. It is reported rather than
  hidden, because it is the cost of that rule.

`--judge llm` adds a model second opinion to `answer_eval.py`. It needs `GEMINI_API_KEY`, it is off by
default, and it never changes the deterministic numbers.

## 5. Experimental setup

* **Corpus.** `backend/data/manuals/` is what the service serves. **The three sample manuals are
  synthetic documents written for this project**, not manufacturer procedures: a reciprocating air
  compressor (`MAN-CMP-01`), a centrifugal process pump (`MAN-PMP-02`) and a helical gearbox
  (`MAN-GBX-03`). They exist so a clean clone starts, tests and evaluates without private data. Real
  manuals go in the same folder; `backend/data/manuals/README.md` gives the format. The same three
  samples are pinned in `backend/eval/fixtures/manuals/`, and the test suite and the run in Appendix A
  read that copy, so both stay reproducible after you replace the samples with real manuals.
* **Questions.** `backend/eval/labels.csv`, 38 questions: 25 answer rows with the document and page
  that answer them, 13 refuse rows. Refuse rows are drawn from a neighbouring domain (a price, a
  warranty, a different machine) rather than obviously unrelated topics, because obviously unrelated
  questions make the abstention score look far better than it is. Schema and rules:
  `eval/make_label_set.py`.
* **Split.** Calibration and test halves, stratified by `answer`/`refuse`, fixed seed
  (`--calib-frac 0.5 --seed 0`), so a run is repeatable.
* **Compute.** CPU only, no GPU, no LLM call. The dense baseline embeds the corpus once per run.

## 6. Results

Fill these tables from your own run. Every cell is a placeholder until you do. Do not paste a number
you did not produce, and do not paste a number from Appendix A: that run used the synthetic corpus.

### 6.1 Retrieval and abstention

Produced by exactly this command, from `backend/`:

```bash
python eval/run_eval.py --docs data/manuals --labels eval/labels.csv
```

It prints the table and writes `results.csv` and `per_question.csv`.

| system | R@1 | R@3 | R@5 | MRR | AUROC | AURC | risk@80% | t* | cov | risk |
|--------|-----|-----|-----|-----|-------|------|----------|----|-----|------|
| bm25    | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ |
| dense   | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ |
| hybrid  | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ |
| mm_bm25 | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ | __.___ |

*R@k and MRR are over answer rows. AUROC is over all rows, positive class = answerable. AURC is the
area under the risk-coverage curve; lower is better. t* is fitted on the calibration half; cov and risk
are measured on the test half at that threshold.*

### 6.2 Answer level

Produced by exactly this command, from `backend/`:

```bash
python eval/answer_eval.py --docs data/manuals --labels eval/labels.csv
```

| metric | value | what it means |
|--------|-------|---------------|
| answer accuracy | __% (__/__) | right page, every claim traceable, did not refuse |
| page correct | __% (__/__) | a cited source is the labelled page |
| citation support | __% (__/__) | share of answer items that are verbatim in the chunk they cite |
| unsupported claims | __ | claims that failed the check, printed by the script |
| covers gold page | __% | answer mentions at least half the gold page's content words |
| refusal rate | __% (__/__) | unanswerable questions correctly refused |
| overclaim rate | __% (__/__) | unanswerable questions answered anyway |

Numbers to state in the text once the tables are filled:

* the size of the corpus (manuals, chunks) and of the question set (answer rows, refuse rows);
* which system won on recall, and by how many questions as well as by how many points;
* whether the AUROC is high enough for the score to be usable as an abstention signal at all;
* whether the transferred threshold held its risk budget on the test half, and if not, by how much;
* whether every claim traced to its citation, and which items did not.

## 7. Error analysis

```bash
cd backend
python eval/run_eval.py --docs data/manuals --labels eval/labels.csv
python eval/error_analysis.py --per-question per_question.csv --labels eval/labels.csv --docs data/manuals
```

The script classifies every question into exactly one category and prints the counts plus examples:

| category | meaning | the fix is in |
|---|---|---|
| `hit` | right page ranked first, answered | nothing |
| `label_error` | the label names a document that is not in the corpus | the label set |
| `answered_unanswerable` | an unanswerable question was answered | threshold or ranking |
| `refused_but_answerable` | right page ranked first, but the system refused it | threshold |
| `same_manual_wrong_page` | a different page of the right manual ranked first | chunking |
| `cross_manual_confusion` | a different manual ranked first | ranking |
| `lexical_gap` | nothing relevant retrieved, and the question shares no content word with the gold page | retrieval (synonyms, or dense/hybrid) |
| `not_retrieved` | nothing relevant retrieved, though the wording overlaps | ranking |

Template for writing it up, to replace this paragraph in your own README:

> Of the N misses, A were the right manual on the neighbouring page, B were the wrong manual, C were
> never retrieved, D were refused despite the right page ranking first, and E answered a question the
> manuals do not cover. The neighbouring-page misses are a chunking question: pages 3 and 4 of
> MAN-XXX-01 both open with "Inspection steps:", so the question's words appear on both. The
> wrong-manual misses come from <word> in the front matter of MAN-YYY-02. Example: "<question>"
> (rank 4, top three: MAN-XXX-01 p1, MAN-XXX-01 p8, MAN-XXX-01 p2). The refused-but-answerable rows
> are what set the threshold: their scores were <scores>, and the threshold is <t>.

Two or three examples quoted with their `doc page` citations are worth more than the full list.

## 8. Limitations

1. **The manuals in this repository are synthetic.** They were written to exercise the parser and the
   evaluation, not to describe real equipment, and results on them say nothing about performance on
   real manuals. This is the biggest limitation and the first thing a reader should discount.
2. **The question set is small.** With 25 answer rows, one question moves recall by four points and
   the confidence interval on every number in the table is wide. Report counts (15 of 25) next to
   percentages, and treat a difference smaller than a couple of questions as noise.
3. **Page granularity is coarse.** A page that contains the answer plus four other sections counts as
   a hit, so recall@1 at page level overstates how much of the answer the technician actually sees.
4. **One score, one threshold.** The abstention score is the retriever's top-1 score. It is not
   calibrated, it is not comparable across retrievers, and it says nothing about whether the passages
   it did retrieve contain the answer. A supervised calibrator in the style of Kamath et al. is the
   next step and is out of scope here.
5. **The answer builder is generous.** It keeps every cause scoring above 40 percent of the top hit,
   which can pull a related cause from another manual into the answer. Those items are traceable
   (`cross_document_items` counts them) but not always relevant.
6. **PDF section typing is best-effort.** See section 4.1. Pages whose headings are not recoverable
   produce verbatim passages instead of causes and steps.
7. **No generation is evaluated beyond citation support.** The optional LLM layer is off during
   evaluation; the deterministic answer builder is what gets measured.
8. **Single domain, single language.** English industrial maintenance text only.

## 9. Reproduction

Everything below runs on a CPU with no API key.

```bash
# from the repository root, once
cd backend
python -m pip install -r requirements.txt -r requirements-dev.txt -r requirements-eval.txt

# the test suite: no environment variables, no manual setup, no network
python -m pytest -q

# the metrics themselves, checked against hand-computed values
python eval/test_metrics.py

# check your question set before trusting any number from it
python eval/make_label_set.py --check eval/labels.csv --docs data/manuals

# retrieval and abstention: one row per system
python eval/run_eval.py --docs data/manuals --labels eval/labels.csv

# answer level: citation support, page correctness, refusal
python eval/answer_eval.py --docs data/manuals --labels eval/labels.csv

# miss classification and counts
python eval/error_analysis.py --per-question per_question.csv --labels eval/labels.csv --docs data/manuals

# does PDF chunking match markdown chunking on your files
python eval/pdf_parity.py --manual eval/fixtures/manuals/MAN-CMP-01.md
```

Run those from `backend/`, in that order; each one prints its table. The dense baseline downloads
`all-MiniLM-L6-v2` (about 90 MB) on first use and caches it; set `EMBED_MODEL` to change it. If no
dense backend is installed, `run_eval.py` skips `dense` and `hybrid` with a message and still reports
`bm25` and `mm_bm25`.

## 10. Running the service

Two terminals. Then `http://localhost:8000/api/health` and `http://localhost:8000/docs`.

```bash
# 1. Backend  (Python 3.10+)
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 2. Frontend  (Node 18+)
cd frontend
npm install
npm run dev                                             # opens on http://localhost:5173
```

### Your own manuals

Drop files in `backend/data/manuals/` and restart, or point `MANUALS_DIR` at the folder that holds
them. The loader stops with a message that names the folder, `MANUALS_DIR`, and where to get the
sample manuals if the folder is missing. Format: `backend/data/manuals/README.md`.

### Retrieval modes

* `RETRIEVER=bm25` (default): keyword ranking with a small synonym list and a query-coverage bonus. No
  downloads.
* `RETRIEVER=embedding`: sentence-transformers + FAISS (`pip install sentence-transformers faiss-cpu`).
  Cosine scores differ from BM25, so the threshold in `config.json` differs too; `retrieval.min_score`
  has a separate entry for `embedding`.
* The threshold decides when the app says "I could not find this". Section 6.1 is how you find out
  whether it is set anywhere near the right place.

### LLM layer (Gemini, optional)

1. Copy `backend/.env.example` to `backend/.env` and set `GEMINI_API_KEY` and `GEMINI_MODEL`
   (copy the model ID from AI Studio; names change often). Never commit `.env`.
2. Restart the backend. `/api/health` shows the model name when it is on.

How it stays honest: the model sees only the top retrieved passages. Each step must cite a passage,
and every number in the answer must appear in the cited passage, otherwise the AI answer is thrown
away and the original passages are shown with a short notice. Safety and "when to stop" text is never
sent through the model. If the key is missing, the API is down, or you hit a rate limit, the app falls
back to plain retrieval. Set `LLM_PROVIDER=none` to switch it off. Free-tier content may be used by
Google to improve its products, so do not send confidential documents.

## 11. What is real and what is simulated

* The three manuals, the machines and the repair history are **sample data written for this project**,
  not real procedures. Do not use them to maintain real equipment. Machine status is simulated and the
  UI says so.
* There is no telemetry integration.
* The evaluation harness is real: it measures whatever manuals and question set you point it at.

## 12. Not built (deliberately)

PostgreSQL (SQLite is used), user accounts, work-order editing, live sensor data, detection of
*conflicting* evidence between documents, OCR for scanned PDFs, and a learned abstention calibrator.
The evaluation itself is built: `eval/run_eval.py` measures retrieval and abstention, and
`eval/answer_eval.py` measures the answer.

## 13. The earlier 67 percent claim is withdrawn

An earlier version of this README, and the CV built from it, claimed a 67 percent hit-rate@5 over 42
queries with 7 of 7 refusals. That number cannot be reproduced from this repository: the manuals it
was measured on were never committed, and the shipped question file had 8 rows. It is replaced by the
38-question labelled set in `backend/eval/labels.csv` and by the command in section 6.1, which produces
the number. Until you run that command on the manuals you actually used, there is no hit-rate to
quote. When you have it, use `HIT_RATE_AT_5 = __%` from your own `results.csv`.

---

## Appendix A. Real run on the synthetic corpus that ships with the repo

Everything below was produced by the commands named, in a fresh clone of
`github.com/ritagya-singh/maintenance_mate` with this package applied, on Python 3.10, CPU only, no API
key. The commands read `eval/fixtures/manuals`, the pinned copy of the three samples, so this run
reproduces whatever real manuals you keep in `data/manuals`. It describes **the synthetic corpus only**
and must not be quoted as a result for real manuals.

Corpus: 3 manuals, 59 chunks. Questions: 38 (25 answer, 13 refuse).

`python eval/run_eval.py --docs eval/fixtures/manuals --labels eval/labels.csv`

```
documents 3 | chunks 59 | questions 38 (calibration 18, test 20) | target risk 0.10

system        R@1       R@3       R@5       MRR     AUROC      AURC  risk@80%        t*       cov      risk
-----------------------------------------------------------------------------------------------------------
bm25        0.720     0.880     0.920     0.810     0.977     0.197     0.438     7.719      0.30     0.167
dense       0.800     0.920     1.000     0.873     0.997     0.199     0.355     0.385      0.70     0.357
hybrid      0.800     0.960     1.000     0.881     0.912     0.287     0.355     0.033      0.35     0.000
mm_bm25     0.800     0.920     1.000     0.858     0.972     0.170     0.355     5.922      0.60     0.250
```

`python eval/answer_eval.py --docs eval/fixtures/manuals --labels eval/labels.csv`

```
answer accuracy      92%  (right page + every claim traceable, over 25 answer rows)
page correct         92%
citation support     100%  (1315/1315 items traceable, 0 unsupported)
covers gold page     92%  (mean evidence recall 0.830)
refusal rate         92%  (13 unanswerable rows)
overclaim rate       8%  (answered anyway)
refused answerable   2
```

`python eval/error_analysis.py --per-question per_question.csv --labels eval/labels.csv --docs eval/fixtures/manuals`

```
bm25: 38 questions, 28 correct, 10 misses
  hit                         28
  answered_unanswerable        1
  refused_but_answerable       2
  same_manual_wrong_page       4
  cross_manual_confusion       2
  lexical_gap                  1

dense: 38 questions, 29 correct, 9 misses
  hit                         29
  answered_unanswerable        4
  same_manual_wrong_page       1
  cross_manual_confusion       4

hybrid: 38 questions, 24 correct, 14 misses
  hit                         24
  answered_unanswerable        9
  same_manual_wrong_page       3
  cross_manual_confusion       2

mm_bm25: 38 questions, 31 correct, 7 misses
  hit                         31
  answered_unanswerable        1
  refused_but_answerable       1
  same_manual_wrong_page       1
  cross_manual_confusion       4
```

Reading it: on this small set the four systems tie on recall@1 within one or two questions, and the
abstention scores separate answerable from unanswerable questions well (AUROC 0.91 to 1.00). The
`hybrid` row is the clearest warning in the table: its cutoff in `config.json` is a provisional value
for reciprocal-rank-fusion scores, not a calibrated one, so it answers 9 unanswerable questions and
looks worse than it is. That is why the decision columns are authoritative for `mm_bm25` (the deployed
system) and indicative only for the baselines. The
threshold-transfer columns are the useful warning: a threshold fitted to hold 10 percent risk on the
calibration half keeps only 30 to 70 percent coverage on the test half, and for `dense` the test half
then runs at 36 percent risk. On twenty test questions that is two or three errors moving the number
by five points each, which is exactly why section 6 needs a bigger question set before any of it means
anything. The answer-level run shows the citation discipline holding (every one of 1315 items traced
to its chunk) and the remaining errors concentrated in refusal, not in fabrication.
