import { Link } from "react-router-dom";
import { api } from "../api";
import { useAsync } from "../hooks";
import { Empty, ErrorBox, Loading } from "../components/ui";

export default function RepairHistory() {
  const { data, loading, error, retry } = useAsync(() => api.history(), []);
  return (
    <div>
      <h1 className="h-page">Repair history</h1>
      <p className="mt-2 text-lg text-ink-soft">What was found and fixed on your machines before.</p>
      {loading && <Loading />}
      {error && <div className="mt-4"><ErrorBox message={error} retry={retry} /></div>}
      {data?.length === 0 && <div className="mt-4"><Empty title="No repairs recorded yet">Finished repairs will show up here.</Empty></div>}
      <ul className="mt-6 space-y-4">
        {data?.map((h) => (
          <li key={h.id} className="card">
            <p className="text-sm text-ink-soft">{h.date} · <Link className="text-brand-dark font-semibold hover:underline" to={`/machines/${h.machine_id}`}>{h.machine_name}</Link></p>
            <p className="mt-1 text-xl font-bold">{h.title}</p>
            <p className="mt-2">{h.summary}</p>
            <p className="mt-2"><b>What fixed it:</b> {h.resolution}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
