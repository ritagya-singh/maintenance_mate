import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Flag, HardHat, ShieldAlert, Wrench } from "lucide-react";
import { api } from "../api";
import { useAsync } from "../hooks";
import Modal from "../components/Modal";
import SourceViewer from "../components/SourceViewer";
import SourceChip from "../components/SourceChip";
import { ErrorBox, Loading } from "../components/ui";

export default function GuideDetail() {
  const { id } = useParams();
  const { data: g, loading, error, retry } = useAsync(() => api.guide(id), [id]);
  const [src, setSrc] = useState(null);
  const [rep, setRep] = useState(false);
  const [note, setNote] = useState("");
  const [page, setPage] = useState("");
  const [err, setErr] = useState("");
  const [sent, setSent] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if (note.trim().length < 5) { setErr("Please say what looks wrong or out of date."); return; }
    try { await api.reportGuide(id, page ? Number(page) : null, note); setRep(false); setNote(""); setPage(""); setErr(""); setSent(true); }
    catch (e2) { setErr(e2.message); }
  }

  if (loading) return <Loading />;
  if (error) return <ErrorBox message={error} retry={retry} />;
  const safety = g.sections.filter((s) => s.kind === "safety");
  const rest = g.sections.filter((s) => s.kind !== "safety");
  const mk = (s) => ({ doc_id: g.id, doc_title: g.title, page: s.page, chunk_id: s.chunk_id });
  return (
    <div className="space-y-8">
      <Link to="/guides" className="inline-flex items-center gap-1 font-semibold text-brand-dark min-h-[44px]"><ArrowLeft size={18} aria-hidden="true" /> All guides</Link>
      <div>
        <p className="font-semibold text-brand-dark">{g.category}</p>
        <h1 className="h-page">{g.title}</h1>
        <p className="mt-2 text-lg"><b>What this is for:</b> {g.purpose}</p>
        <button className="btn-quiet mt-4" onClick={() => setRep(true)}><Flag size={18} aria-hidden="true" /> Report incorrect or outdated instructions</button>
        {sent && <p role="status" className="mt-3 font-semibold text-ok">Thanks, your report was saved for review.</p>}
      </div>

      <div className="grid sm:grid-cols-2 gap-4">
        <section className="card" aria-labelledby="tools"><h2 id="tools" className="flex items-center gap-2 text-lg font-bold"><Wrench size={20} aria-hidden="true" /> Tools you need</h2>
          <ul className="mt-2 list-disc pl-5">{g.tools.map((t) => <li key={t}>{t}</li>)}</ul></section>
        <section className="card" aria-labelledby="ppe"><h2 id="ppe" className="flex items-center gap-2 text-lg font-bold"><HardHat size={20} aria-hidden="true" /> Protective equipment</h2>
          <ul className="mt-2 list-disc pl-5">{g.ppe.map((t) => <li key={t}>{t}</li>)}</ul></section>
      </div>

      {safety.map((s) => (
        <section key={s.chunk_id} className="card bg-crit-tint border-crit/30" aria-label="Safety warnings">
          <h2 className="flex items-center gap-2 text-xl font-bold text-crit"><ShieldAlert aria-hidden="true" /> Safety warnings</h2>
          <ul className="mt-3 list-disc pl-5 space-y-2">{s.items.map((it, i) => <li key={i}>{it}</li>)}</ul>
          <div className="mt-3"><SourceChip source={mk(s)} onOpen={setSrc} /></div>
        </section>
      ))}

      {rest.map((s) => (
        <section key={s.chunk_id} className="card">
          <h2 className="text-xl font-bold">{s.title}</h2>
          {s.kind === "check" ? (
            <ol className="mt-3 space-y-3">{s.items.map((it, i) => (
              <li key={i} className="flex gap-3"><span className="grid place-items-center h-8 w-8 shrink-0 rounded-full bg-brand text-white font-bold" aria-hidden="true">{i + 1}</span><span className="pt-0.5"><span className="sr-only">Step {i + 1}: </span>{it}</span></li>))}</ol>
          ) : (
            <ul className="mt-3 list-disc pl-5 space-y-2">{s.items.map((it, i) => <li key={i}>{it}</li>)}</ul>
          )}
          <div className="mt-4"><SourceChip source={mk(s)} onOpen={setSrc} /></div>
        </section>
      ))}

      {src && <SourceViewer source={src} onClose={() => setSrc(null)} />}
      {rep && (
        <Modal title="Report a problem with this guide" onClose={() => setRep(false)}>
          <form onSubmit={submit}>
            <label htmlFor="pg" className="font-semibold">Page number (optional)</label>
            <input id="pg" type="number" min="1" max={g.pages} value={page} onChange={(e) => setPage(e.target.value)} className="mt-1 w-28 min-h-[48px] rounded-xl border border-line px-3" />
            <label htmlFor="nt" className="mt-4 block font-semibold">What looks wrong or out of date?</label>
            <textarea id="nt" rows={4} value={note} onChange={(e) => setNote(e.target.value)} aria-invalid={!!err} className="mt-1 w-full rounded-xl border border-line p-3 text-lg" />
            {err && <p role="alert" className="mt-1 text-crit">{err}</p>}
            <div className="mt-4 flex gap-3 justify-end">
              <button type="button" className="btn-quiet" onClick={() => setRep(false)}>Cancel</button>
              <button className="btn-primary">Send report</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
