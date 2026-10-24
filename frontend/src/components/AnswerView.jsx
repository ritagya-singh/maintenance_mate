import { useRef, useState } from "react";
import { ChevronDown, History, ListChecks, ShieldAlert, Sparkles, ThumbsDown, ThumbsUp, TriangleAlert, BookOpen, Lightbulb } from "lucide-react";
import { api } from "../api";
import SourceChip from "./SourceChip";

function groupBy(items) {
  const m = new Map();
  items.forEach((i) => { if (!m.has(i.group)) m.set(i.group, []); m.get(i.group).push(i); });
  return [...m.entries()];
}
const cleanGroup = (g) => g.replace(/^(Possible causes|Inspection steps):\s*/i, "").replace(/^./, (c) => c.toUpperCase());

export default function AnswerView({ answer, messageId, simple, setSimple, onOpenSource, onAskFollowUp }) {
  const stepsRef = useRef(null);
  const incRef = useRef(null);
  const [done, setDone] = useState({});
  const [vote, setVote] = useState(null);
  const [voteError, setVoteError] = useState("");
  const [noInc, setNoInc] = useState(false);
  const noEvidence = answer.status === "no_evidence";

  async function sendVote(helpful) {
    setVoteError("");
    try { await api.feedback(messageId, helpful); setVote(helpful); }
    catch (e) { setVoteError(e.message); }
  }

  return (
    <div className="space-y-5">
      <div className="card bg-warn-tint border-warn/30 flex gap-3">
        <TriangleAlert className="text-warn shrink-0 mt-1" aria-hidden="true" />
        <p>{answer.lead}</p>
      </div>

      {!answer.ai && (
        <div className="card">
          <p className={noEvidence ? "font-semibold text-lg" : "text-lg"}>{answer.summary}</p>
          {answer.status === "partial" && <p className="mt-2 font-semibold text-warn">Low confidence match</p>}
        </div>
      )}

      {answer.ai && (answer.ai.answerable ? (
        <section className="card border-brand/50" aria-labelledby="qa-h">
          <h2 id="qa-h" className="flex items-center gap-2 text-xl font-bold"><Sparkles className="text-brand" aria-hidden="true" /> Quick answer</h2>
          {answer.ai.summary && <p className="mt-2 text-lg">{answer.ai.summary}</p>}
          <ol className="mt-3 space-y-3">
            {answer.ai.steps.map((st, i) => (
              <li key={i} className="flex gap-3">
                <span className="grid place-items-center h-8 w-8 shrink-0 rounded-full bg-brand text-white font-bold" aria-hidden="true">{i + 1}</span>
                <span className="pt-0.5"><span className="sr-only">Step {i + 1}: </span>{st.text}
                  {!simple && <span className="ml-2 inline-flex flex-wrap gap-1 align-middle">{st.sources.map((src) => <SourceChip key={src.chunk_id} source={src} onOpen={onOpenSource} short />)}</span>}
                </span>
              </li>
            ))}
          </ol>
          <p className="mt-4 text-sm text-ink-soft">Summarised by AI from the passages below. Numbers were checked against the manual. Always confirm on the original page before acting.</p>
        </section>
      ) : (
        <div className="card"><p className="font-semibold">The manuals I found don’t clearly answer this.</p>
          {answer.ai.summary && <p className="mt-1">{answer.ai.summary}</p>}
          <p className="mt-1 text-ink-soft">Ask your supervisor or a qualified engineer. You can open the closest passages below, but they may not be relevant.</p></div>
      ))}
      {answer.ai_error && !answer.ai && (
        <p role="status" className="text-ink-soft">The AI summary isn’t available right now ({answer.ai_error}) so the original passages are shown instead.</p>
      )}

      {!noEvidence && answer.safety.length > 0 && (
        <section className="card" aria-labelledby="safety-h">
          <h2 id="safety-h" className="flex items-center gap-2 text-xl font-bold"><ShieldAlert className="text-crit" aria-hidden="true" /> Safety first</h2>
          <ul className="mt-3 space-y-3">
            {answer.safety.map((s, i) => (
              <li key={i}>{s.text}</li>
            ))}
          </ul>
          {!simple && <div className="mt-3"><SourceChip source={answer.safety[0].source} onOpen={onOpenSource} /></div>}
        </section>
      )}

      {answer.causes.length > 0 && (
        <section className="card" aria-labelledby="causes-h">
          <h2 id="causes-h" className="flex items-center gap-2 text-xl font-bold"><Lightbulb className="text-brand" aria-hidden="true" /> What might be happening</h2>
          <p className="mt-1 text-ink-soft">These are causes listed in your documents. They are possibilities to check, not a diagnosis.</p>
          {groupBy(answer.causes).map(([g, items]) => (
            <div key={g} className="mt-4">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-semibold">{cleanGroup(g)}</h3>
                {!simple && <SourceChip source={items[0].source} onOpen={onOpenSource} />}
              </div>
              <ul className="mt-2 space-y-2">
                {items.map((c, i) => (
                  <li key={i} className="rounded-xl border border-line p-4">
                    <details open={simple}>
                      <summary className="cursor-pointer font-semibold flex items-center justify-between gap-3 min-h-[32px] list-none">
                        {c.title}
                        {c.why && <span className="flex items-center gap-1 text-sm font-medium text-brand-dark shrink-0">Why this matters <ChevronDown size={16} aria-hidden="true" /></span>}
                      </summary>
                      {c.why && <p className="mt-2">{c.why}</p>}
                    </details>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
      )}

      {answer.checks.length > 0 && (
        <section className="card" aria-labelledby="checks-h" ref={stepsRef} tabIndex={-1}>
          <h2 id="checks-h" className="flex items-center gap-2 text-xl font-bold"><ListChecks className="text-brand" aria-hidden="true" /> What to check next</h2>
          <p className="mt-1 text-ink-soft">Do these in order. Tick each one when it’s done.</p>
          {groupBy(answer.checks).map(([g, items]) => (
            <div key={g} className="mt-4">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-semibold">{cleanGroup(g)}</h3>
                {!simple && <SourceChip source={items[0].source} onOpen={onOpenSource} />}
              </div>
              <ol className="mt-2 space-y-2">
                {items.map((c, i) => {
                  const key = `${g}-${i}`;
                  return (
                    <li key={key} className="rounded-xl border border-line p-4">
                      <label className="flex gap-3 items-start cursor-pointer">
                        <input type="checkbox" className="mt-1 h-6 w-6 shrink-0 accent-[#2F6FB3]" checked={!!done[key]}
                          onChange={() => setDone({ ...done, [key]: !done[key] })} />
                        <span className={done[key] ? "line-through text-ink-soft" : ""}>
                          <span className="font-semibold">Step {i + 1}. </span>{c.step}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ol>
            </div>
          ))}
        </section>
      )}

      {answer.passages?.length > 0 && (
        <section className="card" aria-labelledby="pass-h">
          <details open={!answer.ai}>
            <summary className="cursor-pointer list-none flex items-center justify-between gap-3 min-h-[40px]">
              <h2 id="pass-h" className="flex items-center gap-2 text-xl font-bold"><BookOpen className="text-brand" aria-hidden="true" /> {answer.ai ? (answer.ai.answerable ? "Show source passages" : "Show the closest passages anyway") : "Relevant passages from your documents"}</h2>
              <ChevronDown size={20} aria-hidden="true" />
            </summary>
            <p className="mt-2 text-ink-soft">These are copied word for word from the documents.</p>
            <ul className="mt-3 space-y-3">
              {answer.passages.map((p, i) => (
                <li key={i} className="rounded-xl border border-line p-4"><p>{p.text}</p>
                  <div className="mt-2"><SourceChip source={p.source} onOpen={onOpenSource} /></div></li>
              ))}
            </ul>
          </details>
        </section>
      )}

      {answer.escalate.length > 0 && (
        <section className="card bg-crit-tint border-crit/30" aria-labelledby="esc-h">
          <h2 id="esc-h" className="text-xl font-bold text-crit">When to stop and ask for help</h2>
          <ul className="mt-3 space-y-2 list-disc pl-5">
            {answer.escalate.map((e, i) => <li key={i}>{e.text}</li>)}
          </ul>
        </section>
      )}

      {answer.similar_incidents?.length > 0 && (
        <section className="card" aria-labelledby="inc-h" ref={incRef} tabIndex={-1}>
          <h2 id="inc-h" className="flex items-center gap-2 text-xl font-bold"><History className="text-brand" aria-hidden="true" /> Similar problems fixed before</h2>
          <ul className="mt-3 space-y-3">
            {answer.similar_incidents.map((i) => (
              <li key={i.id} className="rounded-xl border border-line p-4">
                <p className="font-semibold">{i.title}</p>
                <p className="mt-1">{i.summary}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {!noEvidence && answer.sources.length > 0 && (
        <section className="card" aria-labelledby="src-h">
          <h2 id="src-h" className="flex items-center gap-2 text-xl font-bold"><BookOpen className="text-brand" aria-hidden="true" /> Where this information comes from</h2>
          <div className="mt-3 flex flex-wrap gap-2">
            {answer.sources.map((s) => <SourceChip key={s.chunk_id} source={s} onOpen={onOpenSource} />)}
          </div>
        </section>
      )}

      <div className="flex flex-wrap gap-2" aria-label="Next steps">
        {answer.checks.length > 0 && <button className="btn-quiet" onClick={() => stepsRef.current?.scrollIntoView({ behavior: "smooth" }) || stepsRef.current?.focus()}>Show me the inspection steps</button>}
        <button className="btn-quiet" onClick={() => answer.similar_incidents?.length ? incRef.current?.scrollIntoView({ behavior: "smooth" }) : setNoInc(true)}>Find a similar past incident</button>
        <button className="btn-quiet" aria-pressed={simple} onClick={() => setSimple(!simple)}>{simple ? "Show full details" : "Explain this more simply"}</button>
        {answer.sources[0] && <button className="btn-quiet" onClick={() => onOpenSource(answer.sources[0])}>Show the original manual</button>}
      </div>

      {noInc && <p role="status" className="font-semibold">No similar past incident was found for this description.</p>}

      <div className="card flex flex-wrap items-center gap-3">
        <p className="font-semibold">Was this helpful?</p>
        <button className="btn-quiet" aria-pressed={vote === true} disabled={vote !== null} onClick={() => sendVote(true)}><ThumbsUp size={18} aria-hidden="true" /> Yes</button>
        <button className="btn-quiet" aria-pressed={vote === false} disabled={vote !== null} onClick={() => sendVote(false)}><ThumbsDown size={18} aria-hidden="true" /> Not really</button>
        {vote !== null && <p role="status" className="text-ok font-semibold">Thanks, your feedback was saved.</p>}
        {voteError && <p role="alert" className="text-crit">{voteError}</p>}
      </div>
    </div>
  );
}
