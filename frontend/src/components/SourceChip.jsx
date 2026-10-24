import { BookOpen } from "lucide-react";

export default function SourceChip({ source, onOpen, short }) {
  return (
    <button onClick={() => onOpen(source)}
      className="inline-flex max-w-full items-center gap-1.5 rounded-full text-left border border-line bg-white px-3 min-h-[36px] text-sm font-medium text-brand-dark hover:bg-brand-tint">
      <BookOpen size={15} className="shrink-0" aria-hidden="true" />
      <span className="min-w-0 py-1">{short ? `${source.doc_id}, page ${source.page}` : `${source.doc_title}, page ${source.page}`}</span>
    </button>
  );
}
