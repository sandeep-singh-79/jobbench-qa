import React, { useState } from "react";
import { FileCheck2, FileText, RefreshCw } from "lucide-react";
import { JobRecord } from "../api";

interface Props {
  jobs: JobRecord[];
  selectedJobId: number | null;
  jobDetail: any;
  archetypes: string[];
  onSelectJobId: (id: number) => void;
  onGenerate: (id: number, archetype?: string) => Promise<void>;
  busy: boolean;
}

export const CvStudioTab: React.FC<Props> = ({
  jobs,
  selectedJobId,
  jobDetail,
  archetypes,
  onSelectJobId,
  onGenerate,
  busy,
}) => {
  const [archetype, setArchetype] = useState("");
  const currentJob: JobRecord | undefined = jobDetail?.job || jobs.find((j) => j.id === selectedJobId);
  const lint = jobDetail?.lint;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={selectedJobId ?? ""}
            onChange={(e) => onSelectJobId(Number(e.target.value))}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          >
            <option value="" disabled>
              Select a job...
            </option>
            {jobs.map((j) => (
              <option key={j.id} value={j.id}>
                #{j.id} — {j.company} ({j.title}) [{j.status}]
              </option>
            ))}
          </select>

          <select
            value={archetype || currentJob?.archetype || ""}
            onChange={(e) => setArchetype(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          >
            {(archetypes || []).map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </div>

        <button
          onClick={() => selectedJobId && onGenerate(selectedJobId, archetype || currentJob?.archetype)}
          disabled={busy || !selectedJobId}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Generate / Regenerate in staging/
        </button>
      </div>

      {lint && (
        <div
          className={`rounded-xl border p-4 text-xs ${
            lint.passed
              ? "border-emerald-800/60 bg-emerald-950/30 text-emerald-200"
              : "border-rose-800/60 bg-rose-950/30 text-rose-200"
          }`}
        >
          <div className="flex items-center gap-2 font-semibold">
            <FileCheck2 className="h-4 w-4" />
            Zero-Fabrication & Anti-Contamination Linter: {lint.passed ? "PASSED" : "FAILED"}
          </div>
          <div className="mt-1">
            Banned phrases found: {lint.banned_hits?.length || 0} • Leftover artifacts: {lint.leftover_hits?.length || 0}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-white">
            <FileText className="h-4 w-4 text-sky-400" /> Staged Tailored CV Preview
          </h3>
          <div className="mb-2 text-[11px] font-mono text-slate-400">{currentJob?.cv_path || "Not generated yet"}</div>
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-950 p-3 text-xs text-slate-200">
            {jobDetail?.cv_preview || "Click Generate to build the tailored .docx inside staging/."}
          </pre>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-white">
            <FileText className="h-4 w-4 text-emerald-400" /> Cover Letter & Master CV Baseline
          </h3>
          <div className="mb-2 text-[11px] font-mono text-slate-400">
            {currentJob?.cover_letter_path || "Not generated yet"}
          </div>
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-950 p-3 text-xs text-slate-200">
            {jobDetail?.cover_letter_preview || "Cover letter preview appears here."}
          </pre>
        </div>
      </div>
    </div>
  );
};
