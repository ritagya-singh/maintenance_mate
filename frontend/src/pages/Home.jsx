import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BookOpenText, Cog, TriangleAlert } from "lucide-react";
import { api } from "../api";
import { useAsync } from "../hooks";
import { Empty, ErrorBox, Loading, SimulatedNote, StatusBadge } from "../components/ui";
import { EXAMPLES } from "./Ask";

export default function Home() {
  const nav = useNavigate();
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const { data, loading, error, retry } = useAsync(() => api.home(), []);

  function go(q) {
    const v = (q ?? text).trim();
    if (v.length < 3) { setErr("Please describe the problem in a few words, for example “motor is overheating”."); return; }
    nav(`/ask?q=${encodeURIComponent(v)}`);
  }

  return (
    <div className="space-y-10">
      <section aria-labelledby="hello">
        <h1 id="hello" className="h-page max-w-xl">Hello! What can we help you fix today?</h1>
        <p className="mt-3 text-lg text-ink-soft max-w-xl">Tell us what’s happening with your machine. We’ll help you find the right maintenance information, step by step.</p>
        <form onSubmit={(e) => { e.preventDefault(); go(); }} className="card mt-6">
          <label htmlFor="home-q" className="sr-only">Describe the problem</label>
          <textarea id="home-q" rows={3} value={text} onChange={(e) => setText(e.target.value)}
            aria-invalid={!!err} aria-describedby={err ? "home-err" : undefined}
            placeholder="Describe the problem in your own words…"
            className="w-full rounded-xl border border-line p-4 text-xl resize-none" />
          {err && <p id="home-err" role="alert" className="mt-1 text-crit">{err}</p>}
          <div className="mt-3 flex flex-wrap gap-2 items-center">
            {EXAMPLES.map((e) => <button type="button" key={e} className="btn-quiet !min-h-[44px] !text-base" onClick={() => go(e)}>{e}</button>)}
          </div>
          <button className="btn-primary mt-4 w-full sm:w-auto text-lg">Help me troubleshoot</button>
        </form>
      </section>

      {loading && <Loading text="Getting your machines and guides…" />}
      {error && <ErrorBox message={error} retry={retry} />}
      {data && (
        <>
          <section aria-labelledby="attn">
            <h2 id="attn" className="text-2xl font-bold">Machines that need attention</h2>
            <div className="mt-1"><SimulatedNote /></div>
            {data.needs_attention.length === 0 ? (
              <div className="mt-4"><Empty title="All clear">No machines are flagged right now.</Empty></div>
            ) : (
              <ul className="mt-4 grid sm:grid-cols-2 gap-4">
                {data.needs_attention.map((m) => (
                  <li key={m.id} className="card">
                    <Link to={`/machines/${m.id}`} className="font-bold text-lg hover:underline">{m.name}</Link>
                    <p className="text-ink-soft">{m.location}</p>
                    <div className="mt-3"><StatusBadge status={m.status} /></div>
                    {m.open_issues[0] && <p className="mt-3">{m.open_issues[0]}</p>}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="alerts">
            <h2 id="alerts" className="text-2xl font-bold">Active maintenance alerts</h2>
            {data.alerts.length === 0 ? <p className="mt-3 text-ink-soft">No active alerts.</p> : (
              <ul className="mt-4 space-y-2">
                {data.alerts.map((a, i) => (
                  <li key={i}><Link to={`/machines/${a.machine_id}`} className="card !p-4 flex gap-3 items-start hover:bg-brand-tint">
                    <TriangleAlert className="text-warn shrink-0 mt-0.5" aria-hidden="true" />
                    <span><b>{a.machine}:</b> {a.text}</span></Link></li>
                ))}
              </ul>
            )}
          </section>

          <div className="grid md:grid-cols-2 gap-8">
            <section aria-labelledby="rm">
              <h2 id="rm" className="text-2xl font-bold">Recently viewed machines</h2>
              {data.recent_machines.length === 0 ? <p className="mt-3 text-ink-soft">Machines you open will show up here.</p> : (
                <ul className="mt-4 space-y-2">{data.recent_machines.map((m) => (
                  <li key={m.id}><Link to={`/machines/${m.id}`} className="card !p-4 flex items-center gap-3 hover:bg-brand-tint"><Cog size={20} aria-hidden="true" />{m.name}</Link></li>))}</ul>)}
            </section>
            <section aria-labelledby="rg">
              <h2 id="rg" className="text-2xl font-bold">Recently used guides</h2>
              {data.recent_guides.length === 0 ? <p className="mt-3 text-ink-soft">Guides you open will show up here.</p> : (
                <ul className="mt-4 space-y-2">{data.recent_guides.map((g) => (
                  <li key={g.id}><Link to={`/guides/${g.id}`} className="card !p-4 flex items-center gap-3 hover:bg-brand-tint"><BookOpenText size={20} aria-hidden="true" />{g.title}</Link></li>))}</ul>)}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
