import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, BookOpenText, Flag } from "lucide-react";
import { api } from "../api";
import { useAsync } from "../hooks";
import Modal from "../components/Modal";
import { Empty, ErrorBox, Loading, SimulatedNote, StatusBadge } from "../components/ui";

export default function MachineDetail() {
  const { id } = useParams();
  const { data: m, loading, error, retry } = useAsync(() => api.machine(id), [id]);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [ok, setOk] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if (text.trim().length < 5) { setErr("Please add a few words about what you noticed."); return; }
    setErr(""); setSaving(true);
    try { await api.reportProblem(id, text); setOpen(false); setText(""); setOk(true); retry(); }
    catch (e2) { setErr(e2.message); }
    finally { setSaving(false); }
  }

  if (loading && !m) return <Loading />;
  if (error) return <ErrorBox message={error} retry={retry} />;
  return (
    <div className="space-y-8">
      <Link to="/machines" className="inline-flex items-center gap-1 font-semibold text-brand-dark min-h-[44px]"><ArrowLeft size={18} aria-hidden="true" /> All machines</Link>
      <div>
        <h1 className="h-page">{m.name}</h1>
        <p className="mt-1 text-ink-soft text-lg">{m.asset_id} · {m.location} · {m.category}</p>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <StatusBadge status={m.status} />
          <Link to={`/ask?machine=${m.id}`} className="btn-primary">Ask for help with this machine</Link>
          <button className="btn-quiet" onClick={() => setOpen(true)}><Flag size={18} aria-hidden="true" /> Report a problem</button>
        </div>
        <div className="mt-3"><SimulatedNote /></div>
        {ok && <p role="status" className="mt-3 font-semibold text-ok">Thanks, your report was added to this machine.</p>}
      </div>

      <section className="card" aria-labelledby="iss">
        <h2 id="iss" className="text-xl font-bold">Reported issues</h2>
        {m.open_issues.length === 0 ? <p className="mt-2 text-ink-soft">No issues reported.</p> :
          <ul className="mt-3 list-disc pl-5 space-y-1">{m.open_issues.map((i, k) => <li key={k}>{i}</li>)}</ul>}
        <p className="mt-4 text-ink-soft">Last maintenance: <b className="text-ink">{m.last_maintenance}</b></p>
      </section>

      <section aria-labelledby="wo" className="card">
        <h2 id="wo" className="text-xl font-bold">Open work orders</h2>
        {m.work_orders.length === 0 ? <p className="mt-2 text-ink-soft">No open work orders.</p> :
          <ul className="mt-3 space-y-2">{m.work_orders.map((w) => <li key={w.id}><b>{w.id}</b>: {w.title} ({w.state})</li>)}</ul>}
      </section>

      <section aria-labelledby="man">
        <h2 id="man" className="text-xl font-bold">Manuals for this machine</h2>
        <ul className="mt-3 space-y-2">{m.manual_details.map((d) => (
          <li key={d.id}><Link to={`/guides/${d.id}`} className="card !p-4 flex items-center gap-3 hover:bg-brand-tint"><BookOpenText size={20} aria-hidden="true" />{d.title}</Link></li>))}</ul>
      </section>

      <section aria-labelledby="rh">
        <h2 id="rh" className="text-xl font-bold">Repair history</h2>
        {m.history.length === 0 ? <div className="mt-3"><Empty title="No repairs recorded">Past repairs for this machine will appear here.</Empty></div> :
          <ul className="mt-3 space-y-3">{m.history.map((h) => (
            <li key={h.id} className="card !p-4"><p className="font-semibold">{h.title} <span className="font-normal text-ink-soft">({h.date})</span></p>
              <p className="mt-1">{h.summary}</p><p className="mt-1 text-ink-soft">Fix: {h.resolution}</p></li>))}</ul>}
      </section>

      {open && (
        <Modal title="Report a problem" onClose={() => setOpen(false)}>
          <form onSubmit={submit}>
            <label htmlFor="rp" className="font-semibold">What did you notice on {m.name}?</label>
            <textarea id="rp" rows={4} value={text} onChange={(e) => setText(e.target.value)} aria-invalid={!!err}
              className="mt-2 w-full rounded-xl border border-line p-3 text-lg" placeholder="For example: loud grinding noise since the start of shift" />
            {err && <p role="alert" className="mt-1 text-crit">{err}</p>}
            <div className="mt-4 flex gap-3 justify-end">
              <button type="button" className="btn-quiet" onClick={() => setOpen(false)}>Cancel</button>
              <button className="btn-primary" disabled={saving}>{saving ? "Saving…" : "Save report"}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
