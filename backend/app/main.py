import json
import os
import sys
import time

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import config, db, llm, trace
from . import docs as docs_mod
from .answer import build_answer, evaluate_evidence
from .docs import Chunk, ManualsError, load_documents
from .retrieval import BM25Retriever, build_retriever

MANUALS = config.manuals_dir()

app = FastAPI(title="Maintenance Mate API")
app.add_middleware(CORSMiddleware,
                   allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])

def _load_manuals_or_stop(folder):
    """Load the corpus, or stop with the message that says how to fix it.

    This runs at import, before uvicorn prints anything: a missing manuals folder is
    the most common first-run problem, and a SystemExit here prints the fix on its own
    instead of burying it in a traceback.
    """
    try:
        return load_documents(folder)
    except ManualsError as exc:
        print("\nMaintenance Mate cannot start.\n\n" + str(exc) + "\n", file=sys.stderr)
        raise SystemExit(1) from None


DOCS = _load_manuals_or_stop(MANUALS)
RETRIEVER = None
INCIDENT_RETRIEVER = None


@app.on_event("startup")
def startup():
    global RETRIEVER, INCIDENT_RETRIEVER
    db.init()
    RETRIEVER = build_retriever([c for d in DOCS.values() for c in d.chunks])
    with db.conn() as c:
        rows = [json.loads(r["data"]) for r in c.execute("SELECT data FROM incidents")]
    INCIDENT_RETRIEVER = BM25Retriever([
        Chunk(i["id"], i["manual_id"], i["title"], 0, "incident", "note", [i["summary"]],
              f'{i["title"]}. {i["summary"]} {i["resolution"]}') for i in rows])


def _machine(c, mid):
    r = c.execute("SELECT data FROM machines WHERE id=?", (mid,)).fetchone()
    if not r:
        raise HTTPException(404, "Machine not found")
    m = json.loads(r["data"])
    reports = c.execute("SELECT text, created FROM machine_reports WHERE machine_id=? ORDER BY created DESC", (mid,)).fetchall()
    m["open_issues"] = [x["text"] for x in reports] + m["open_issues"]
    if reports and m["status"] == "normal":
        m["status"] = "attention"
    m["history"] = [json.loads(r["data"]) for r in c.execute(
        "SELECT data FROM incidents WHERE machine_id=? ORDER BY json_extract(data,'$.date') DESC", (mid,))]
    m["manual_details"] = [{"id": d, "title": DOCS[d].title} for d in m["manuals"] if d in DOCS]
    m["status_is_simulated"] = True
    return m


def _touch(kind, ref):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO recent VALUES(?,?,?)", (kind, ref, db.now()))


@app.get("/api/health")
def health():
    return {"ok": True, "retriever": RETRIEVER.name, "documents": len(DOCS),
            "chunks": sum(len(d.chunks) for d in DOCS.values()),
            "llm": llm.model_name() if llm.enabled() else "none (retrieval-only)",
            "threshold": config.min_score(RETRIEVER.name),
            "coverage_gate": config.coverage_gate(),
            "manuals_dir": str(MANUALS),
            "load_warnings": list(docs_mod.LAST_WARNINGS),
            "log": str(config.log_path()) if config.logging_enabled() else "off"}


@app.get("/api/home")
def home():
    with db.conn() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM machines")]
        machines = [_machine(c, i) for i in ids]
        rec = lambda k: [r["ref"] for r in c.execute("SELECT ref FROM recent WHERE kind=? ORDER BY ts DESC LIMIT 4", (k,))]
        recent_m, recent_g = rec("machine"), rec("guide")
    need = [m for m in machines if m["status"] != "normal"]
    need.sort(key=lambda m: 0 if m["status"] == "alert" else 1)
    return {"needs_attention": need,
            "alerts": [{"machine_id": m["id"], "machine": m["name"], "text": i} for m in need for i in m["open_issues"]][:6],
            "recent_machines": [m for m in machines if m["id"] in recent_m],
            "recent_guides": [{"id": g, "title": DOCS[g].title} for g in recent_g if g in DOCS]}


@app.get("/api/machines")
def machines():
    with db.conn() as c:
        return [_machine(c, r["id"]) for r in c.execute("SELECT id FROM machines")]


@app.get("/api/machines/{mid}")
def machine(mid: str):
    with db.conn() as c:
        m = _machine(c, mid)
    _touch("machine", mid)
    return m


class ProblemReport(BaseModel):
    text: str = Field(min_length=5, max_length=500)


@app.post("/api/machines/{mid}/report")
def report_problem(mid: str, body: ProblemReport):
    with db.conn() as c:
        _machine(c, mid)
        c.execute("INSERT INTO machine_reports(machine_id,text,created) VALUES(?,?,?)", (mid, body.text.strip(), db.now()))
    return {"ok": True}


@app.get("/api/guides")
def guides():
    return [{"id": d.id, "title": d.title, "category": d.category, "purpose": d.purpose, "pages": len(d.pages)}
            for d in DOCS.values()]


@app.get("/api/guides/{gid}")
def guide(gid: str):
    d = DOCS.get(gid)
    if not d:
        raise HTTPException(404, "Guide not found")
    _touch("guide", gid)
    sections = [{"title": c.section, "kind": c.kind, "items": c.items, "page": c.page, "chunk_id": c.chunk_id}
                for c in d.chunks]
    return {"id": d.id, "title": d.title, "category": d.category, "purpose": d.purpose,
            "tools": [t.strip() for t in d.tools.split(",") if t.strip()],
            "ppe": [t.strip() for t in d.ppe.split(",") if t.strip()],
            "pages": len(d.pages), "sections": sections}


@app.get("/api/docs/{gid}/pages/{n}")
def page(gid: str, n: int):
    d = DOCS.get(gid)
    if not d or n not in d.pages:
        raise HTTPException(404, "Page not found")
    return {"doc_id": gid, "title": d.title, "page": n, "total_pages": len(d.pages),
            "sections": [{"title": c.section, "kind": c.kind, "items": c.items, "chunk_id": c.chunk_id}
                         for c in d.chunks if c.page == n]}


class GuideReport(BaseModel):
    page: int | None = None
    note: str = Field(min_length=5, max_length=500)


@app.post("/api/guides/{gid}/report")
def report_guide(gid: str, body: GuideReport):
    if gid not in DOCS:
        raise HTTPException(404, "Guide not found")
    with db.conn() as c:
        c.execute("INSERT INTO guide_reports(doc_id,page,note,created) VALUES(?,?,?,?)", (gid, body.page, body.note.strip(), db.now()))
    return {"ok": True}


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=600)
    machine_id: str | None = None
    conversation_id: int | None = None


@app.get("/api/search")
def search(q: str = Query(min_length=3, max_length=600),
           k: int = Query(default=0, ge=0, le=50),
           machine_id: str | None = None):
    """Retrieval only: the ranked chunks, their scores and the abstention decision.

    This is the endpoint to reach for when a question got the wrong answer, or no
    answer: it shows exactly what the retriever saw and which gate refused, without
    writing a conversation or calling a model.
    """
    top_k = k or config.top_k()
    hits = RETRIEVER.search(q, k=top_k)
    if machine_id:
        with db.conn() as c:
            manuals = _machine(c, machine_id)["manuals"]
        hits = sorted(((c, s * 1.3 if c.doc_id in manuals else s) for c, s in hits), key=lambda x: -x[1])
    evidence = evaluate_evidence(hits, RETRIEVER.name, q, n_documents=len(DOCS))
    return {
        "query": q,
        "retriever": RETRIEVER.name,
        "k": top_k,
        "threshold": evidence["threshold"],
        "coverage_gate": evidence["coverage_gate"],
        "decision": {
            "status": "no_evidence" if evidence["reason_code"] else "retrieved",
            "reason_code": evidence["reason_code"] or "retrieval_ok",
        },
        "evidence": {k2: v for k2, v in evidence.items() if k2 != "reason_code"},
        "hits": [{"chunk_id": c.chunk_id, "doc_id": c.doc_id, "doc_title": c.doc_title,
                  "page": c.page, "section": c.section, "kind": c.kind,
                  "score": round(float(s), 4), "text": c.text}
                 for c, s in hits],
    }


@app.post("/api/ask")
def ask(body: Ask):
    started = time.perf_counter()
    request_id = trace.new_request_id()
    q = body.question.strip()
    machine_manuals = []
    if body.machine_id:
        with db.conn() as c:
            machine_manuals = _machine(c, body.machine_id)["manuals"]
    hits = RETRIEVER.search(q, k=config.top_k())
    if machine_manuals:  # prefer the manuals that belong to the selected machine
        hits = sorted(((c, s * 1.3 if c.doc_id in machine_manuals else s) for c, s in hits), key=lambda x: -x[1])
    answer = build_answer(hits, DOCS, RETRIEVER.name, q)
    answer = llm.enrich(answer, q)
    answer["trace_id"] = request_id
    inc = [{"id": c.chunk_id, "title": c.doc_title, "summary": c.items[0]}
           for c, s in INCIDENT_RETRIEVER.search(q, k=2) if s >= 1.5]
    answer["similar_incidents"] = inc
    with db.conn() as c:
        cid = body.conversation_id
        if not cid:
            cid = c.execute("INSERT INTO conversations(title,machine_id,created) VALUES(?,?,?)",
                            (q[:80], body.machine_id, db.now())).lastrowid
        c.execute("INSERT INTO messages(conversation_id,role,content,created) VALUES(?,?,?,?)", (cid, "user", q, db.now()))
        mid = c.execute("INSERT INTO messages(conversation_id,role,content,created) VALUES(?,?,?,?)",
                        (cid, "assistant", json.dumps(answer), db.now())).lastrowid
    trace.log_decision(trace.build_record(
        request_id=request_id, question=q, retriever=RETRIEVER.name, hits=hits,
        threshold=answer.get("evidence", {}).get("threshold", config.min_score(RETRIEVER.name)),
        coverage_gate=answer.get("evidence", {}).get("coverage_gate", config.coverage_gate()),
        decision=answer, latency_ms=(time.perf_counter() - started) * 1000.0,
        machine_id=body.machine_id))
    return {"conversation_id": cid, "message_id": mid, "answer": answer}


@app.get("/api/conversations")
def conversations():
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT id,title,machine_id,created FROM conversations ORDER BY created DESC LIMIT 30")]


@app.get("/api/conversations/{cid}")
def conversation(cid: int):
    with db.conn() as c:
        rows = c.execute("SELECT id,role,content,created FROM messages WHERE conversation_id=? ORDER BY id", (cid,)).fetchall()
    if not rows:
        raise HTTPException(404, "Conversation not found")
    return [{"id": r["id"], "role": r["role"],
             "content": json.loads(r["content"]) if r["role"] == "assistant" else r["content"]} for r in rows]


class Feedback(BaseModel):
    message_id: int
    helpful: bool
    note: str = Field(default="", max_length=500)


@app.post("/api/feedback")
def feedback(body: Feedback):
    with db.conn() as c:
        c.execute("INSERT INTO feedback(message_id,helpful,note,created) VALUES(?,?,?,?)",
                  (body.message_id, int(body.helpful), body.note, db.now()))
    return {"ok": True}


@app.get("/api/history")
def history():
    with db.conn() as c:
        return [json.loads(r["data"]) | {"machine_name": _machine(c, r["machine_id"])["name"]}
                for r in c.execute("SELECT data, machine_id FROM incidents ORDER BY json_extract(data,'$.date') DESC")]
