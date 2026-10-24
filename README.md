# Maintenance Mate

Source-grounded troubleshooting for factory technicians. Every cause, check and safety line is copied
from a maintenance document and carries a clickable page citation. An optional Gemini layer turns
retrieved PDF passages into a short answer with steps, and the answer is validated (see below).

## Run it

Two terminals.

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

Tests: `cd backend && pip install pytest httpx reportlab && pytest -q`

## Your own manuals

Drop files in `backend/data/manuals/` and restart the backend.

* `.md` (best): front matter (`id`, `title`, `category`, `purpose`, `tools`, `ppe`), then `## Page N`
  blocks containing `### Safety`, `### Possible causes: ...` (bullets as `Title — plain explanation`),
  `### Inspection steps: ...` (numbered) and optionally `### When to stop and escalate`.
  These headings are what let the answer be split into causes / checks / safety. See the three samples.
* `.pdf`: indexed per paragraph with page numbers. Results appear under "Relevant passages from your
  documents", word for word, because a PDF has no structure to split into steps.

## What is real and what is simulated

* The three manuals and the machines/repair history are **sample data I wrote**, not real procedures.
  Do not use them to maintain real equipment. Machine status is simulated, and the UI says so.
* There is no telemetry integration.

## Retrieval modes

* `RETRIEVER=bm25` (default): keyword ranking with a small synonym list. No downloads.
* `RETRIEVER=embedding`: sentence-transformers + FAISS (`pip install sentence-transformers faiss-cpu`).
  **Not run in the environment this was built in** (no access to Hugging Face), so test it yourself.
  Cosine scores differ from BM25, so check `MIN_SCORE` in `backend/app/answer.py`.
* `MIN_SCORE["bm25"]` is an absolute cutoff tuned on the 3 sample manuals. It decides when the app says
  "I could not find this". Re-tune it when you add many documents.

## LLM layer (Gemini, optional)

1. Copy `backend/.env.example` to `backend/.env` and set `GEMINI_API_KEY` and `GEMINI_MODEL`
   (copy the model ID from AI Studio; names change often). Never commit `.env`.
2. Restart the backend. `/api/health` shows the model name when it is on.

How it stays honest: the model sees only the top retrieved passages. Each step must cite a passage,
and every number in the answer must appear in the cited passage, otherwise the AI answer is thrown away
and the original passages are shown with a short notice. Safety and "when to stop" text is never sent
through the model. If the key is missing, the API is down, or you hit a rate limit, the app falls back to
plain retrieval. Set `LLM_PROVIDER=none` to switch it off.
Tested with a mocked model only. The first real call is yours: if you see HTTP 403/404, change the model ID.
Free-tier content may be used by Google to improve its products, so don't send confidential documents.

## Not built (deliberately)

PostgreSQL (SQLite is used), user accounts, work-order editing, live sensor data, detection of
*conflicting* evidence between documents, OCR for scanned PDFs, and an automatic evaluation script
(next step: a list of questions with known correct pages and a hit-rate report).
