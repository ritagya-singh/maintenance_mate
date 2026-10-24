import { Link } from "react-router-dom";
import { api } from "../api";
import { useAsync } from "../hooks";
import { ErrorBox, Loading, SimulatedNote, StatusBadge } from "../components/ui";

export default function Machines() {
  const { data, loading, error, retry } = useAsync(() => api.machines(), []);
  return (
    <div>
      <h1 className="h-page">My machines</h1>
      <div className="mt-2"><SimulatedNote /></div>
      {loading && <Loading />}
      {error && <div className="mt-4"><ErrorBox message={error} retry={retry} /></div>}
      <ul className="mt-6 grid sm:grid-cols-2 gap-4">
        {data?.map((m) => (
          <li key={m.id}>
            <Link to={`/machines/${m.id}`} className="card block hover:bg-brand-tint h-full">
              <p className="text-xl font-bold">{m.name}</p>
              <p className="text-ink-soft">{m.asset_id} · {m.location}</p>
              <div className="mt-3"><StatusBadge status={m.status} /></div>
              <p className="mt-3 text-ink-soft">{m.open_issues.length ? `${m.open_issues.length} reported issue${m.open_issues.length > 1 ? "s" : ""}` : "No reported issues"}</p>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
