"""Retrievers. Both expose: search(query, k) -> list[(Chunk, score)].

BM25Retriever      : default. No downloads, works offline. BM25 plus a query-coverage
                     bonus; the bonus can be switched off so the evaluation can compare
                     the deployed scorer with plain BM25.
EmbeddingRetriever : sentence-transformers + FAISS. Enable with RETRIEVER=embedding.

Dense retrieval is an alternative path, not the main one: the default stays lexical
because it needs no model download and no GPU, and eval/run_eval.py reports what the
dense and hybrid baselines actually buy on your own corpus before you switch.
The abstention threshold per retriever lives in config.json, not here.
"""
from __future__ import annotations
import math
import os
import re
from collections import Counter

from .docs import Chunk

STOP = set("""a an and are as at be but by for from has have i in is it its my of on or so that the
their there these this to was were what when which with we our not no does do still keeps keep very
more than into if then them they you your can will just how why do does i me my we would should could am any all""".split())

# Light synonym expansion so technician wording maps to manual wording
SYNONYMS = {
    "overheating": ["hot", "temperature", "heat", "overheat"],
    "hot": ["overheating", "temperature", "heat"],
    "vibrating": ["vibration", "shaking"],
    "shaking": ["vibration"],
    "noise": ["noisy", "rumbling", "grinding", "knocking"],
    "stopping": ["stoppage", "trip", "stops", "stopped"],
    "stops": ["stopping", "trip", "stoppage"],
    "pressure": ["psi", "bar"],
    "leak": ["leaks", "leaking", "drips"],
}


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s", "ion"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def tokenize(text: str, expand: bool = False) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]
    if expand:
        extra = [s for w in words for s in SYNONYMS.get(w, [])]
        words += extra
    return [_stem(w) for w in words]


def coverage(query: str, text: str) -> float:
    """Share of the question's meaningful words (or their synonyms) found in the text."""
    ct = set(tokenize(text))
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in STOP]
    if not words:
        return 1.0
    hit = 0
    for w in words:
        alts = {_stem(w)} | {_stem(x) for x in SYNONYMS.get(w, [])}
        if any(a in ct or (len(a) >= 4 and any(a in t for t in ct)) for a in alts):
            hit += 1
    return hit / len(words)


class BM25Retriever:
    name = "bm25"

    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.75,
                 use_coverage_bonus: bool = True):
        self.chunks = chunks
        self.k1, self.b = k1, b
        # use_coverage_bonus=False gives plain BM25, which eval/baselines.py uses as a
        # baseline so the deployed scorer can be compared with the plain one.
        self.use_coverage_bonus = use_coverage_bonus
        self.docs = [tokenize(c.text + " " + c.doc_title) for c in chunks]
        self.avgdl = sum(len(d) for d in self.docs) / max(len(self.docs), 1)
        df: Counter = Counter()
        for d in self.docs:
            df.update(set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.tf = [Counter(d) for d in self.docs]

    
    def search(self, query: str, k: int = 6):
        q = tokenize(query, expand=True)
        scored = []

        for i, tf in enumerate(self.tf):
            dl = len(self.docs[i])
            bm25_score = 0.0

            for t in q:
                if t in tf:
                    f = tf[t]
                    bm25_score += (
                        self.idf[t] * f * (self.k1 + 1)
                        / (
                            f + self.k1 * (
                                1 - self.b + self.b * dl / max(self.avgdl, 1)
                            )
                        )
                    )

            # Give a small bonus when a passage covers more query terms.
            coverage_score = coverage(query, self.chunks[i].text) if self.use_coverage_bonus else 0.0
            final_score = bm25_score + 2.0 * coverage_score

            if final_score > 0:
                scored.append((self.chunks[i], final_score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:k]



class EmbeddingRetriever:
    """Semantic retrieval. Needs: sentence-transformers, faiss-cpu, and internet on first run
    to download the model (set EMBED_MODEL to change it). Scores are cosine similarity (0-1)."""
    name = "embedding"

    def __init__(self, chunks: list[Chunk]):
        import faiss
        import numpy as np
        from sentence_transformers import SentenceTransformer

        self.chunks = chunks
        self.model = SentenceTransformer(os.getenv("EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
        vecs = self.model.encode([c.text for c in chunks], normalize_embeddings=True)
        self.index = faiss.IndexFlatIP(vecs.shape[1])
        self.index.add(np.asarray(vecs, dtype="float32"))

    def search(self, query: str, k: int = 6):
        import numpy as np
        q = self.model.encode([query], normalize_embeddings=True)
        scores, idx = self.index.search(np.asarray(q, dtype="float32"), k)
        return [(self.chunks[i], float(s)) for s, i in zip(scores[0], idx[0]) if i >= 0]


def build_retriever(chunks: list[Chunk]):
    """Build the retriever named in config (RETRIEVER overrides config.json)."""
    from . import config          # local import keeps this module import-light
    if config.retriever_name().lower() == "embedding":
        return EmbeddingRetriever(chunks)
    return BM25Retriever(chunks)
