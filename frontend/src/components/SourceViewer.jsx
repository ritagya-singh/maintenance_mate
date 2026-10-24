import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "../api";
import { useAsync } from "../hooks";
import Modal from "./Modal";
import { ErrorBox, Loading } from "./ui";

export default function SourceViewer({ source, onClose }) {
  const [page, setPage] = useState(source.page);
  const { data, loading, error, retry } = useAsync(() => api.page(source.doc_id, page), [source.doc_id, page]);
  return (
    <Modal title={source.doc_title} onClose={onClose} wide>
      {loading && <Loading text="Opening the original manual…" />}
      {error && <ErrorBox message={error} retry={retry} />}
      {data && (
        <>
          <div className="flex items-center justify-between mb-4">
            <button className="btn-quiet" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              <ChevronLeft size={18} aria-hidden="true" /> Previous page
            </button>
            <p className="font-semibold" aria-live="polite">Page {data.page} of {data.total_pages}</p>
            <button className="btn-quiet" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>
              Next page <ChevronRight size={18} aria-hidden="true" />
            </button>
          </div>
          <div className="space-y-4">
            {data.sections.map((s) => {
              const hit = s.chunk_id === source.chunk_id;
              return (
                <section key={s.chunk_id} className={`rounded-2xl p-4 border ${hit ? "border-brand bg-brand-tint" : "border-line bg-white"}`}>
                  <h3 className="font-semibold">
                    {s.title} {hit && <span className="ml-2 text-sm font-semibold text-brand-dark">(the passage used for your answer)</span>}
                  </h3>
                  <ul className="mt-2 space-y-2 list-disc pl-5">
                    {s.items.map((it, i) => <li key={i}>{it}</li>)}
                  </ul>
                </section>
              );
            })}
          </div>
        </>
      )}
    </Modal>
  );
}
