import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAsync } from "../hooks";
import { Empty, ErrorBox, Loading } from "../components/ui";

export default function Guides() {
  const { data, loading, error, retry } = useAsync(() => api.guides(), []);
  const [q, setQ] = useState("");
  const list = data?.filter((g) => `${g.title} ${g.category} ${g.purpose}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div>
      <h1 className="h-page">Maintenance guides</h1>
      <p className="mt-2 text-lg text-ink-soft">Approved procedures, one step at a time.</p>
      <label htmlFor="gq" className="sr-only">Search guides</label>
      <input id="gq" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search guides, for example “conveyor”"
        className="mt-5 w-full min-h-[52px] rounded-xl border border-line px-4 text-lg" />
      {loading && <Loading />}
      {error && <div className="mt-4"><ErrorBox message={error} retry={retry} /></div>}
      {list?.length === 0 && <div className="mt-4"><Empty title="No guides match that search">Try a shorter word, such as “motor” or “pressure”.</Empty></div>}
      <ul className="mt-6 grid sm:grid-cols-2 gap-4">
        {list?.map((g) => (
          <li key={g.id}><Link to={`/guides/${g.id}`} className="card block h-full hover:bg-brand-tint">
            <p className="text-sm font-semibold text-brand-dark">{g.category}</p>
            <p className="mt-1 text-xl font-bold">{g.title}</p>
            <p className="mt-2 text-ink-soft">{g.purpose}</p>
            <p className="mt-3 text-sm">{g.pages} pages</p>
          </Link></li>
        ))}
      </ul>
    </div>
  );
}
