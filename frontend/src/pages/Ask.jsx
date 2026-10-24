import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { MessageSquarePlus, Send } from "lucide-react";
import { api } from "../api";
import { useAsync } from "../hooks";
import AnswerView from "../components/AnswerView";
import SourceViewer from "../components/SourceViewer";
import { ErrorBox, Loading } from "../components/ui";

export const EXAMPLES = [
  "My motor is overheating.",
  "The conveyor belt keeps stopping.",
  "I hear an unusual noise from the motor.",
  "Hydraulic pressure is lower than normal.",
];

export default function Ask() {
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState("");
  const [machineId, setMachineId] = useState(params.get("machine") || "");
  const [messages, setMessages] = useState([]);
  const [conv, setConv] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [validation, setValidation] = useState("");
  const [simple, setSimple] = useState(false);
  const [source, setSource] = useState(null);
  const bottom = useRef(null);
  const started = useRef(false);

  const machines = useAsync(() => api.machines(), []);
  const past = useAsync(() => api.conversations(), [conv, messages.length === 0]);

  async function send(q, mid = machineId) {
    const question = (q ?? text).trim();
    if (question.length < 3) { setValidation("Please describe the problem in a few words, for example “motor is overheating”."); return; }
    setValidation(""); setError(""); setBusy(true);
    setMessages((m) => [...m, { role: "user", text: question }]);
    setText("");
    try {
      const r = await api.ask(question, mid || null, conv);
      setConv(r.conversation_id);
      setMessages((m) => [...m, { role: "assistant", answer: r.answer, id: r.message_id }]);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const q = params.get("q");
    if (q) { send(q, params.get("machine") || ""); setParams({}, { replace: true }); }
    // eslint-disable-next-line
  }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, busy]);

  async function openPast(id) {
    setError(""); setBusy(true);
    try {
      const rows = await api.conversation(id);
      setMessages(rows.map((r) => r.role === "user" ? { role: "user", text: r.content } : { role: "assistant", answer: r.content, id: r.id }));
      setConv(id);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  function reset() { setMessages([]); setConv(null); setError(""); setText(""); }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[minmax(0,1fr)_260px] gap-8">
      <div className="min-w-0">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <h1 className="h-page">Ask for help</h1>
          {messages.length > 0 && <button className="btn-quiet" onClick={reset}><MessageSquarePlus size={18} aria-hidden="true" /> New problem</button>}
        </div>

        <div className="mt-6 space-y-6">
          {messages.length === 0 && !busy && (
            <div className="card">
              <p className="font-semibold">Not sure where to start? Try one of these:</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {EXAMPLES.map((e) => <button key={e} className="btn-quiet" onClick={() => send(e)}>{e}</button>)}
              </div>
            </div>
          )}
          {messages.map((m, i) => m.role === "user" ? (
            <div key={i} className="flex justify-end"><p className="max-w-[85%] rounded-2xl bg-brand text-white px-5 py-3 text-lg">{m.text}</p></div>
          ) : (
            <AnswerView key={i} answer={m.answer} messageId={m.id} simple={simple} setSimple={setSimple} onOpenSource={setSource} />
          ))}
          {busy && <Loading text="Searching your maintenance documents. This usually takes a moment…" />}
          {error && <ErrorBox message={error} />}
          <div ref={bottom} />
        </div>

        <form onSubmit={(e) => { e.preventDefault(); send(); }} className="card mt-6">
          <label htmlFor="q" className="font-semibold">{messages.length ? "Anything else? Describe it here" : "What’s happening with your machine?"}</label>
          <textarea id="q" rows={3} value={text} onChange={(e) => setText(e.target.value)}
            aria-describedby={validation ? "q-err" : undefined} aria-invalid={!!validation}
            placeholder="Describe the problem in your own words…"
            className="mt-2 w-full rounded-xl border border-line p-3 text-lg resize-none" />
          {validation && <p id="q-err" role="alert" className="text-crit mt-1">{validation}</p>}
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 w-full sm:w-auto min-w-0">
              <span className="font-medium">Machine</span>
              <select value={machineId} onChange={(e) => setMachineId(e.target.value)} className="min-h-[48px] min-w-0 flex-1 sm:flex-none max-w-full rounded-xl border border-line px-3 bg-white">
                <option value="">Not sure / any machine</option>
                {machines.data?.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.asset_id})</option>)}
              </select>
            </label>
            <button className="btn-primary w-full sm:w-auto sm:ml-auto" disabled={busy}><Send size={18} aria-hidden="true" /> Help me troubleshoot</button>
          </div>
        </form>
      </div>

      <aside aria-label="Earlier conversations">
        <h2 className="text-lg font-bold">Earlier conversations</h2>
        {past.loading && <Loading />}
        {past.error && <p role="alert" className="text-crit mt-2">{past.error}</p>}
        {past.data?.length === 0 && <p className="mt-2 text-ink-soft">Nothing here yet. Your questions will be saved so you can come back to them.</p>}
        <ul className="mt-3 space-y-2">
          {past.data?.map((c) => (
            <li key={c.id}><button onClick={() => openPast(c.id)} className={`w-full text-left rounded-xl border px-4 py-3 min-h-[48px] ${c.id === conv ? "border-brand bg-brand-tint" : "border-line bg-white hover:bg-brand-tint"}`}>{c.title}</button></li>
          ))}
        </ul>
      </aside>
      {source && <SourceViewer source={source} onClose={() => setSource(null)} />}
    </div>
  );
}
