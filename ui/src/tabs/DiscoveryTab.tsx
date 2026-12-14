import React, { useState } from "react";
import { AlertTriangle, Check, Pause, Search, Trash2 } from "lucide-react";
import { JobRecord } from "../api";

interface Props {
  jobs: JobRecord[];
  portals: Record<string, any>;
  onDiscover: (payload: Record<string, unknown>) => Promise<void>;
  onDecision: (id: number, action: "approve" | "hold" | "discard") => Promise<void>;
  onSelectJob: (id: number, tab: number) => void;
  busy: boolean;
}

export const DiscoveryTab: React.FC<Props> = ({
  jobs,
  portals,
  onDiscover,
  onDecision,
  onSelectJob,
  busy,
}) => {
  const [company, setCompany] = useState("");
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("Remote");
  const [url, setUrl] = useState("");
  const [jdText, setJdText] = useState("");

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

      {/* Fitment Scorecards */}
      <div className="space-y-3">
        {jobs.map((job) => (
          <div key={job.id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-base font-semibold text-white">{job.title}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">{job.company}</span>
                  <span className="rounded bg-indigo-950 px-2 py-0.5 text-xs text-indigo-300">{job.work_mode}</span>
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-400">{job.status}</span>
                </div>
                <div className="mt-1 text-xs text-slate-400">
                  {job.verification_status} • Portal: {job.portal} • Verdict: <strong className="text-slate-200">{job.verdict}</strong>
                </div>
              </div>
              <div className="text-right">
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

            <div className="mt-4 flex flex-wrap gap-2">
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
        ))}
      </div>
    </div>
  );
};
