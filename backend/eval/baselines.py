"""Retrieval baselines behind one interface, so one command can compare them.

    python eval/run_eval.py --docs eval/fixtures/manuals --labels eval/fixtures/labels.csv

Every system exposes the same two things:

    name                          a short label used in the results table
    search(query, k) -> [(chunk, score), ...]     best first, at most k items

`chunk` is the repo's own app.docs.Chunk, so a chunk keeps its document id and
page number and the citation metric can check them directly.

Systems
-------
bm25     Plain Okapi BM25: lowercase word tokens, a short stoplist, no stemming,
         no synonyms. This is the honest baseline. It is deliberately dumber
         than app/retrieval.py, which adds synonym expansion and a coverage
         bonus, so the two numbers are not the same thing.
dense    all-MiniLM-L6-v2 sentence embeddings, cosine similarity. Runs on CPU in
         a few seconds for a few hundred chunks. Backend is picked at runtime:
         sentence-transformers if it is installed, otherwise fastembed (onnx
         runtime, no torch, ~90 MB). Same model either way.
hybrid   Reciprocal rank fusion of bm25 and dense, k = 60, the value from
         Cormack et al., SIGIR 2009. Needs no score normalisation, which is why
         it is used here rather than a weighted sum: BM25 scores and cosine
         similarities are not on the same scale.
mm_bm25  The repo's own BM25Retriever, imported from app/retrieval.py, so the
         existing system can be compared against the baselines on the same
         questions. Needs patches/0001-eval-hooks.patch applied; without the
         patch it still runs, with the coverage bonus always on.

Nothing here calls an LLM. Retrieval is measured on its own.
"""
from __future__ import annotations

import math
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Retriever", "BM25", "Dense", "HybridRRF", "MaintenanceMateBM25",
           "load_chunks", "build_systems", "SYSTEMS"]

DEFAULT_EMBED_MODEL = os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
RRF_K = 60

STOP = set("""a an and are as at be been but by can could did do does for from had has have how i if
in into is it its me my no not of on or our should so than that the their them then there these they
this to was were what when where which who why will with would you your""".split())

TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens with stopwords removed. No stemming on purpose."""
    return [w for w in TOKEN.findall(text.lower()) if w not in STOP]


# --------------------------------------------------------------- interface ---

class Retriever:
    """Base class: subclasses implement search(query, k)."""

    name = "base"

    def search(self, query: str, k: int = 10) -> list[tuple]:
        raise NotImplementedError


# ------------------------------------------------------------------- bm25 ----

class BM25(Retriever):
    """Okapi BM25 over the chunk text, k1 = 1.5, b = 0.75."""

    name = "bm25"

    def __init__(self, chunks: list, k1: float = 1.5, b: float = 0.75):
        self.chunks = list(chunks)
        self.k1, self.b = k1, b
        self.tokens = [tokenize(c.text) for c in self.chunks]
        self.tf = [Counter(t) for t in self.tokens]
        self.len = [len(t) for t in self.tokens]
        self.avgdl = (sum(self.len) / len(self.len)) if self.len else 0.0
        df: Counter = Counter()
        for t in self.tokens:
            df.update(set(t))
        n = len(self.chunks)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    def _score(self, q: list[str], i: int) -> float:
        tf, dl = self.tf[i], self.len[i]
        s = 0.0
        for w in q:
            f = tf.get(w)
            if not f:
                continue
            denom = f + self.k1 * (1 - self.b + self.b * dl / max(self.avgdl, 1e-9))
            s += self.idf[w] * f * (self.k1 + 1) / denom
        return s

    def search(self, query: str, k: int = 10) -> list[tuple]:
        q = tokenize(query)
        scored = [(self.chunks[i], self._score(q, i)) for i in range(len(self.chunks))]
        scored = [x for x in scored if x[1] > 0]
        scored.sort(key=lambda x: -x[1])
        return scored[:k]


# ------------------------------------------------------------------ dense ----

class _Embedder:
    """all-MiniLM-L6-v2 through whichever light backend is installed."""

    def __init__(self, model_name: str = DEFAULT_EMBED_MODEL):
        self.model_name = model_name
        self.backend = None
        try:
            from sentence_transformers import SentenceTransformer  # noqa: F401
            self._st = SentenceTransformer(model_name)
            self.backend = "sentence-transformers"
        except Exception:
            self._st = None
        if self.backend is None:
            try:
                from fastembed import TextEmbedding
                self._fe = TextEmbedding(model_name=model_name)
                self.backend = "fastembed"
            except Exception as exc:  # pragma: no cover - environment dependent
                raise RuntimeError(
                    "No dense embedding backend available. Install one of:\n"
                    "  pip install fastembed                  (light, no torch, recommended)\n"
                    "  pip install sentence-transformers      (heavier, needs torch)\n"
                    f"Underlying error: {exc}"
                ) from None

    def encode(self, texts: list[str]):
        import numpy as np
        if self.backend == "sentence-transformers":
            v = self._st.encode(list(texts), normalize_embeddings=True,
                                batch_size=32, show_progress_bar=False)
            return np.asarray(v, dtype="float32")
        v = np.asarray(list(self._fe.embed(list(texts), batch_size=32)), dtype="float32")
        # fastembed does not normalise for every model, so normalise here and use
        # the dot product as cosine similarity everywhere.
        norms = np.linalg.norm(v, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return v / norms


class Dense(Retriever):
    """Cosine similarity over MiniLM sentence embeddings."""

    name = "dense"

    def __init__(self, chunks: list, embedder: _Embedder | None = None,
                 model_name: str = DEFAULT_EMBED_MODEL):
        self.chunks = list(chunks)
        self.embedder = embedder or _Embedder(model_name)
        self.backend = self.embedder.backend
        self.matrix = self.embedder.encode([c.text for c in self.chunks])

    def search(self, query: str, k: int = 10) -> list[tuple]:
        import numpy as np
        q = self.embedder.encode([query])[0]
        sims = self.matrix @ q
        order = np.argsort(-sims)
        return [(self.chunks[i], float(sims[i])) for i in order[:k]]

    def full_ranking(self, query: str) -> list[tuple]:
        import numpy as np
        q = self.embedder.encode([query])[0]
        sims = self.matrix @ q
        order = np.argsort(-sims)
        return [(self.chunks[i], float(sims[i])) for i in order]


# ----------------------------------------------------------------- hybrid ----

class HybridRRF(Retriever):
    """Reciprocal rank fusion of two ranked lists. No score scaling needed."""

    name = "hybrid"

    def __init__(self, chunks: list, embedder: _Embedder | None = None,
                 model_name: str = DEFAULT_EMBED_MODEL, rrf_k: int = RRF_K):
        self.chunks = list(chunks)
        self.bm25 = BM25(chunks)
        self.dense = Dense(chunks, embedder=embedder, model_name=model_name)
        self.rrf_k = rrf_k
        self.backend = self.dense.backend

    def _fuse(self, rankings: list[list[tuple]]) -> list[tuple]:
        fused: dict[int, float] = {}
        by_id = {id(c): c for r in rankings for c, _ in r}
        for ranking in rankings:
            for rank, (chunk, _s) in enumerate(ranking, start=1):
                key = id(chunk)
                fused[key] = fused.get(key, 0.0) + 1.0 / (self.rrf_k + rank)
        out = [(by_id[k], v) for k, v in fused.items()]
        out.sort(key=lambda x: -x[1])
        return out

    def search(self, query: str, k: int = 10) -> list[tuple]:
        return self._fuse([self.bm25.search(query, k=len(self.chunks)),
                           self.dense.full_ranking(query)])[:k]


# ------------------------------------------------------- the repo's own BM25 --

class MaintenanceMateBM25(Retriever):
    """app/retrieval.py BM25Retriever, adapted to the same interface.

    Its score is BM25 plus a flat 2.0 x query-coverage bonus, which is why the
    app's MIN_SCORE cutoff is an absolute number rather than a scale-free one.
    patches/0001-eval-hooks.patch adds a `use_coverage_bonus` switch so the eval
    can measure the repo's system with the bonus on and off.
    """

    name = "mm_bm25"

    def __init__(self, chunks: list, use_coverage_bonus: bool = True):
        from app.retrieval import BM25Retriever      # the repo's module
        self.chunks = list(chunks)
        self.use_coverage_bonus = use_coverage_bonus
        try:
            self.r = BM25Retriever(self.chunks, use_coverage_bonus=use_coverage_bonus)
        except TypeError:
            # patch not applied: the upstream class only has (chunks, k1, b)
            print("note: app/retrieval.py is unpatched; mm_bm25 always uses the "
                  "coverage bonus. Apply patches/0001-eval-hooks.patch to switch it off.",
                  file=sys.stderr)
            self.r = BM25Retriever(self.chunks)

    def search(self, query: str, k: int = 10) -> list[tuple]:
        return self.r.search(query, k=k)


# ------------------------------------------------------------------ wiring ---

def _add_repo_to_path(repo_root: Path) -> None:
    backend = repo_root / "backend"
    for p in (str(backend), str(backend / "app")):
        if p not in sys.path:
            sys.path.insert(0, p)


def load_chunks(docs_dir: Path, repo_root: Path) -> tuple[list, dict]:
    """Load manuals with the repo's own parser, so chunking is identical everywhere.

    Returns (chunks, documents). Raises SystemExit with a useful message when the
    folder is missing, which is the most common first-run problem.
    """
    _add_repo_to_path(repo_root)
    from app.docs import load_documents
    docs_dir = Path(docs_dir)
    if not docs_dir.exists():
        raise SystemExit(
            f"No manual folder at {docs_dir}.\n"
            "Pass --docs with the folder that holds your .md or .pdf manuals, for example:\n"
            "  python eval/run_eval.py --docs data/manuals --labels eval/labels.csv\n"
            "or run the bundled fixtures with --docs eval/fixtures/manuals."
        )
    docs = load_documents(docs_dir)
    if not docs:
        raise SystemExit(f"No .md or .pdf manuals found in {docs_dir}.")
    chunks = [c for d in docs.values() for c in d.chunks]
    if not chunks:
        raise SystemExit(f"{docs_dir} has documents but no chunks; check the '## Page N' headers.")
    return chunks, docs


SYSTEMS = ("bm25", "dense", "hybrid", "mm_bm25")


def build_systems(names: list[str], chunks: list, model_name: str = DEFAULT_EMBED_MODEL) -> dict:
    """Build the requested systems. A system that cannot start is reported, not fatal."""
    built: dict[str, Retriever] = {}
    embedder = None
    for name in names:
        try:
            if name == "bm25":
                built[name] = BM25(chunks)
            elif name == "dense":
                embedder = embedder or _Embedder(model_name)
                built[name] = Dense(chunks, embedder=embedder)
            elif name == "hybrid":
                embedder = embedder or _Embedder(model_name)
                built[name] = HybridRRF(chunks, embedder=embedder)
            elif name == "mm_bm25":
                built[name] = MaintenanceMateBM25(chunks)
            else:
                raise SystemExit(f"Unknown system {name!r}. Choose from {', '.join(SYSTEMS)}.")
        except Exception as exc:
            print(f"skipping {name}: {exc}", file=sys.stderr)
    if not built:
        raise SystemExit("No system could be built.")
    return built
