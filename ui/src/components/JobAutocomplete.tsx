import React, { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Search, X } from "lucide-react";
import { JobRecord } from "../api";

interface Props {
  jobs: JobRecord[];
  selectedJobId: number | null;
  onSelectJobId: (id: number) => void;
  placeholder?: string;
}

const formatJobLabel = (j: JobRecord): string =>
  `#${j.id} — ${j.company} (${j.title}) [${j.status}]`;

export const JobAutocomplete: React.FC<Props> = ({
  jobs,
  selectedJobId,
  onSelectJobId,
  placeholder = "Type company, title, #ID, or status to search jobs...",
}) => {
  const selectedJob = useMemo(
    () => jobs.find((j) => j.id === selectedJobId) || null,
    [jobs, selectedJobId]
  );

  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIdx, setActiveIdx] = useState(0);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onDocClick = (ev: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return jobs.slice(0, 50);
    const filtered = jobs.filter((j) => {
      const hay = `#${j.id} ${j.company} ${j.title} ${j.status} ${j.portal}`.toLowerCase();
      return hay.includes(q);
    });
    return filtered.slice(0, 50);
  }, [jobs, query]);

  useEffect(() => {
    setActiveIdx(0);
  }, [query, open]);

  const handleSelect = (job: JobRecord) => {
    onSelectJobId(job.id);
    setQuery("");
    setOpen(false);
  };

  const displayValue = open ? query : selectedJob ? formatJobLabel(selectedJob) : query;

  return (
    <div ref={containerRef} className="relative min-w-[280px] flex-1 max-w-xl">
      <div className="relative flex items-center">
        <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-slate-400" />
        <input
          type="text"
          value={displayValue}
          onFocus={() => {
            setQuery("");
            setOpen(true);
          }}
          onChange={(e) => {
            setQuery(e.target.value);
            if (!open) setOpen(true);
          }}
          onKeyDown={(e) => {
            if (!open && (e.key === "ArrowDown" || e.key === "Enter")) {
              setOpen(true);
              return;
            }
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActiveIdx((idx) => Math.min(Math.max(matches.length - 1, 0), idx + 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActiveIdx((idx) => Math.max(0, idx - 1));
            } else if (e.key === "Enter" && open && matches[activeIdx]) {
              e.preventDefault();
              handleSelect(matches[activeIdx]);
            } else if (e.key === "Escape") {
              setQuery("");
              setOpen(false);
            }
          }}
          placeholder={placeholder}
          aria-label="Job selector autocomplete"
          className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pl-8 pr-14 text-xs text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
        />
        <div className="absolute right-1.5 flex items-center gap-0.5">
          {open && query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              title="Clear search"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
            title="Toggle job list"
          >
            <ChevronDown className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {open && (
        <div className="absolute z-30 mt-1 max-h-64 w-full overflow-auto rounded-lg border border-slate-700 bg-slate-950 shadow-xl">
          {matches.length === 0 ? (
            <div className="px-3 py-2 text-xs text-slate-400">No matching jobs found.</div>
          ) : (
            matches.map((j, idx) => {
              const isSelected = j.id === selectedJobId;
              const isHighlighted = idx === activeIdx;
              return (
                <button
                  key={j.id}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    handleSelect(j);
                  }}
                  onMouseEnter={() => setActiveIdx(idx)}
                  className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs ${
                    isHighlighted
                      ? "bg-indigo-950/90 text-white"
                      : isSelected
                        ? "bg-slate-900 text-indigo-300"
                        : "text-slate-200 hover:bg-slate-900"
                  }`}
                >
                  <span className="truncate">
                    <span className="font-mono text-indigo-300">#{j.id}</span>{" "}
                    <span className="font-semibold">{j.company}</span> — {j.title}
                  </span>
                  <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                    {j.status}
                  </span>
                </button>
              );
            })
          )}
        </div>
      )}
    </div>
  );
};
