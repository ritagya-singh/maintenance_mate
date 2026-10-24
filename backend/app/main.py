import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import db
from .answer import build_answer
from .docs import Chunk, load_documents
from . import llm
from .retrieval import BM25Retriever, build_retriever

MANUALS = Path(os.getenv("MANUALS_DIR", Path(__file__).resolve().parent.parent / "data" / "manuals"))

app = FastAPI(title="Maintenance Mate API")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])

DOCS = {}
RETRIEVER = None
INCIDENT_RETRIEVER = None


@app.on_event("startup")
def startup():
    global DOCS, RETRIEVER, INCIDENT_RETRIEVER
    db.init()
    DOCS = load_documents(MANUALS)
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
            "chunks": sum(len(d.chunks) for d in DOCS.values()), "llm": llm.model_name() if llm.enabled() else "none (retrieval-only)"}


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


@app.post("/api/ask")
def ask(body: Ask):
    q = body.question.strip()
    machine_manuals = []
    if body.machine_id:
        with db.conn() as c:
            machine_manuals = _machine(c, body.machine_id)["manuals"]
    hits = RETRIEVER.search(q, k=10)
    if machine_manuals:  # prefer the manuals that belong to the selected machine
        hits = sorted(((c, s * 1.3 if c.doc_id in machine_manuals else s) for c, s in hits), key=lambda x: -x[1])
    answer = llm.enrich(build_answer(hits, DOCS, RETRIEVER.name, q), q)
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
