import { AlertTriangle, CheckCircle2, Loader2, OctagonAlert, RefreshCw } from "lucide-react";

const STATUS = {
  normal: { label: "Running normally", cls: "bg-ok-tint text-ok", Icon: CheckCircle2 },
  attention: { label: "Needs a look", cls: "bg-warn-tint text-warn", Icon: AlertTriangle },
  alert: { label: "Needs attention now", cls: "bg-crit-tint text-crit", Icon: OctagonAlert },
};

export function StatusBadge({ status }) {
  const s = STATUS[status] || STATUS.normal;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-semibold ${s.cls}`}>
      <s.Icon size={16} aria-hidden="true" /> {s.label}
    </span>
  );
}

export function SimulatedNote() {
  return (
    <p className="text-sm text-ink-soft">
      Machine status shown here is sample data for this demo. It is not live sensor data.
    </p>
  );
}

export function Loading({ text = "Loading…" }) {
  return (
    <div role="status" className="flex items-center gap-3 text-ink-soft py-8">
      <Loader2 className="animate-spin" size={22} aria-hidden="true" /> {text}
    </div>
  );
}

export function ErrorBox({ message, retry }) {
  return (
    <div role="alert" className="card border-crit/40 bg-crit-tint">
      <p className="font-semibold text-crit">That didn’t work</p>
      <p className="mt-1">{message}</p>
      {retry && (
        <button onClick={retry} className="btn-quiet mt-4"><RefreshCw size={18} aria-hidden="true" /> Try again</button>
      )}
    </div>
  );
}

export function Empty({ title, children }) {
  return (
    <div className="card text-center py-10">
      <p className="font-semibold text-lg">{title}</p>
      <div className="mt-2 text-ink-soft">{children}</div>
    </div>
  );
}
