import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileText,
  Pause,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { JobRecord } from "../api";

interface Props {
  jobs: JobRecord[];
  portals: Record<string, any>;
  onDiscover: (payload: Record<string, unknown>) => Promise<void>;
  onDecision: (id: number, action: "approve" | "hold" | "discard") => Promise<void>;
  onFetchJd: (id: number) => Promise<void>;
  onSelectJob: (id: number, tab: number) => void;
  busy: boolean;
}

const isSafeHttpUrl = (u?: string): boolean => Boolean(u && /^https?:\/\//i.test(u.trim()));

export const DiscoveryTab: React.FC<Props> = ({
  jobs,
  portals,
  onDiscover,
  onDecision,
  onFetchJd,
  onSelectJob,
  busy,
}) => {
  const [company, setCompany] = useState("");
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("Remote");
  const [url, setUrl] = useState("");
  const [jdText, setJdText] = useState("");
  const [expandedJobs, setExpandedJobs] = useState<Record<number, boolean>>({});
  const [statusFilter, setStatusFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");

  const toggleExpanded = (id: number) =>
    setExpandedJobs((prev) => ({ ...prev, [id]: !prev[id] }));

  const filteredJobs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return jobs.filter((j) => {
      if (statusFilter && j.status !== statusFilter) return false;
      if (!q) return true;
      const hay = `${j.title} ${j.company} ${j.location} ${j.portal} ${j.jd_text}`.toLowerCase();
      return hay.includes(q);
    });
  }, [jobs, statusFilter, searchQuery]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onDiscover({
      company: company || undefined,
      title: title || undefined,
      location: location || undefined,
      url: url || undefined,
      jd_text: jdText || undefined,
    });
    setCompany("");
    setTitle("");
    setUrl("");
    setJdText("");
  };

  return (
    <div className="space-y-6">
      {/* Portal Controls */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
        <h3 className="mb-3 text-sm font-semibold text-white">Portal Scrapers (Hybrid Driver Matrix)</h3>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {Object.entries(portals || {}).map(([name, p]: [string, any]) => (
            <div key={name} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white">{name}</span>
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                    p.driver === "ego-lite" ? "bg-purple-950 text-purple-300" : "bg-sky-950 text-sky-300"
                  }`}
                >
                  {p.driver}
                </span>
              </div>
              <div className="mt-1 text-[11px] text-slate-500">Fallback: {p.fallback_driver}</div>
              <button
                onClick={() => onDiscover({ portal: name })}
                disabled={busy || !p.enabled}
                className="mt-2 w-full rounded bg-slate-800 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
              >
                Scan {name}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Manual JD / URL Paste */}
      <form onSubmit={handleSubmit} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
          <Search className="h-4 w-4 text-indigo-400" /> Ingest JD / Direct Portal URL
        </h3>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <input
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            placeholder="Company Name"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Job Title (e.g. Test Architect)"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
          <input
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            placeholder="Location (Remote / Gurugram / Delhi / Noida)"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="Portal or ATS URL"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
        </div>
        <textarea
          rows={4}
          value={jdText}
          onChange={(e) => setJdText(e.target.value)}
          placeholder="Paste raw job description here (sanitized as untrusted data before triage)..."
          className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-xs text-white"
        />
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          Run Phase A Discovery & Fitment
        </button>
      </form>

      {/* Fitment Scorecards + Filter Bar */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-xs">
          <div className="font-semibold text-white">
            Discovered Jobs &amp; Fitment Review{" "}
            <span className="ml-1 font-normal text-slate-400">
              (Showing {filteredJobs.length} of {jobs.length} — click any job title to inspect JD &amp; portal link)
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter title, company, stack..."
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            >
              <option value="">All Statuses</option>
              <option value="discovered">discovered (Pending Approval)</option>
              <option value="approved">approved</option>
              <option value="ready_to_sync">ready_to_sync / Ready to Apply</option>
              <option value="applied">applied</option>
              <option value="hold">hold / Decision Pending</option>
              <option value="discarded">discarded</option>
            </select>
          </div>
        </div>

        {filteredJobs.map((job) => {
          const isOpen = Boolean(expandedJobs[job.id]);
          const hasPortalUrl = isSafeHttpUrl(job.url);
          const fitEntries = Object.entries(job.fit_breakdown || {});
          return (
            <div key={job.id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => toggleExpanded(job.id)}
                      className="inline-flex items-center gap-1.5 text-left text-base font-semibold text-white hover:text-indigo-300"
                      title="Click to inspect full job description, fit breakdown, and details"
                    >
                      {isOpen ? (
                        <ChevronDown className="h-4 w-4 shrink-0 text-indigo-400" />
                      ) : (
                        <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />
                      )}
                      <span>{job.title}</span>
                    </button>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">{job.company}</span>
                    <span className="rounded bg-indigo-950 px-2 py-0.5 text-xs text-indigo-300">{job.work_mode}</span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-400">{job.status}</span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
                    <span>
                      Location: <strong className="text-slate-200">{job.location || "Unspecified"}</strong>
                    </span>
                    <span>•</span>
                    <span>
                      Salary: <strong className="text-slate-200">{job.salary || "Undisclosed"}</strong>
                    </span>
                    <span>•</span>
                    <span>
                      Posted: <strong className="text-slate-200">{job.posted_date || "-"}</strong>
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
                    <span>{job.verification_status}</span>
                    <span>•</span>
                    <span>Portal: {job.portal}</span>
                    <span>•</span>
                    <span>
                      Verdict: <strong className="text-slate-200">{job.verdict}</strong>
                    </span>
                    {hasPortalUrl && (
                      <>
                        <span>•</span>
                        <a
                          href={job.url.trim()}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-medium text-sky-400 hover:underline"
                        >
                          Open Portal Posting <ExternalLink className="h-3 w-3" />
                        </a>
                      </>
                    )}
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div className="text-2xl font-bold text-emerald-400">{job.fit_score.toFixed(1)}/10</div>
                  <div className="text-[11px] text-slate-400">Archetype: {job.archetype}</div>
                </div>
              </div>

              {job.ats_collision_flag && (
                <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-800/60 bg-amber-950/40 p-2.5 text-xs text-amber-200">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                  <div>
                    <strong>ATS Multi-Requisition Guardrail:</strong> {job.ats_notes}
                  </div>
                </div>
              )}

              {job.watchouts && job.watchouts.length > 0 && (
                <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-slate-300">
                  {job.watchouts.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              )}

              {isOpen && (
                <div className="mt-3 rounded-lg border border-slate-700/80 bg-slate-950/80 p-3.5 text-xs space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-indigo-300">
                      <FileText className="h-3.5 w-3.5" /> Job Description &amp; Triage Details
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      {hasPortalUrl && (
                        <>
                          <a
                            href={job.url.trim()}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 rounded border border-sky-700/70 bg-sky-950/70 px-2.5 py-1 text-[11px] font-medium text-sky-200 hover:bg-sky-900/70"
                          >
                            Open in Portal <ExternalLink className="h-3 w-3" />
                          </a>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => onFetchJd(job.id)}
                            className="inline-flex items-center gap-1 rounded border border-indigo-700/70 bg-indigo-950/70 px-2.5 py-1 text-[11px] font-medium text-indigo-200 hover:bg-indigo-900/70 disabled:opacity-50"
                          >
                            <RefreshCw className="h-3 w-3" /> Fetch Live JD
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {fitEntries.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {fitEntries.map(([k, v]) => (
                        <span key={k} className="rounded bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300">
                          {k}: <strong className="text-emerald-300">{String(v)}</strong>
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="max-h-72 overflow-auto whitespace-pre-wrap rounded border border-slate-800/80 bg-slate-900/60 p-3 text-slate-200 leading-relaxed">
                    {job.jd_text?.trim()
                      ? job.jd_text
                      : "No description cached locally yet. Use 'Open in Portal' or 'Fetch Live JD' to inspect the full posting."}
                  </div>

                  {hasPortalUrl && (
                    <div className="truncate text-[11px] text-slate-500">
                      URL:{" "}
                      <a
                        href={job.url.trim()}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-sky-400 hover:underline"
                      >
                        {job.url}
                      </a>
                    </div>
                  )}
                </div>
              )}

              <div className="mt-4 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => toggleExpanded(job.id)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
                >
                  <FileText className="h-3.5 w-3.5" /> {isOpen ? "Hide Details" : "View Details / JD"}
                </button>
                <button
                  onClick={async () => {
                    await onDecision(job.id, "approve");
                    onSelectJob(job.id, 2);
                  }}
                  disabled={busy}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
                >
                  <Check className="h-3.5 w-3.5" /> Approve for Prep
                </button>
                <button
                  onClick={() => onDecision(job.id, "hold")}
                  disabled={busy}
                  className="inline-flex items-center gap-1 rounded-lg bg-amber-700/80 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-600"
                >
                  <Pause className="h-3.5 w-3.5" /> Hold
                </button>
                <button
                  onClick={() => onDecision(job.id, "discard")}
                  disabled={busy}
                  className="inline-flex items-center gap-1 rounded-lg bg-rose-800/80 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-700"
                >
                  <Trash2 className="h-3.5 w-3.5" /> Discard
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
