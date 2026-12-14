import React from "react";
import { CloudUpload, ExternalLink, MousePointerClick } from "lucide-react";
import { JobRecord } from "../api";

interface Props {
  jobs: JobRecord[];
  selectedJobId: number | null;
  onSelectJobId: (id: number) => void;
  onSync: (id: number) => Promise<void>;
  onPrefill: (id: number) => Promise<void>;
  onMarkApplied: (id: number) => Promise<void>;
  prefillResult: any;
  busy: boolean;
}

export const SyncPrefillTab: React.FC<Props> = ({
  jobs,
  selectedJobId,
  onSelectJobId,
  onSync,
  onPrefill,
  onMarkApplied,
  prefillResult,
  busy,
}) => {
  const current = jobs.find((j) => j.id === selectedJobId);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <select
          value={selectedJobId ?? ""}
          onChange={(e) => onSelectJobId(Number(e.target.value))}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
        >
          <option value="" disabled>
            Select ready job...
          </option>
          {jobs.map((j) => (
            <option key={j.id} value={j.id}>
              #{j.id} — {j.company} ({j.title}) [{j.status}]
            </option>
          ))}
        </select>

        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => selectedJobId && onSync(selectedJobId)}
            disabled={busy || !selectedJobId}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
          >
            <CloudUpload className="h-3.5 w-3.5" /> Sync Drive & Sheets
          </button>
          <button
            onClick={() => selectedJobId && onPrefill(selectedJobId)}
            disabled={busy || !selectedJobId}
            className="inline-flex items-center gap-1.5 rounded-lg bg-purple-600 px-3 py-2 text-xs font-semibold text-white hover:bg-purple-500 disabled:opacity-50"
          >
            <MousePointerClick className="h-3.5 w-3.5" /> Launch ego-lite Prefill (Pause Before Submit)
          </button>
          <button
            onClick={() => selectedJobId && onMarkApplied(selectedJobId)}
            disabled={busy || !selectedJobId}
            className="rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            Confirm Submitted (Mark Applied)
          </button>
        </div>
      </div>

      {current && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-2">
            <h3 className="text-sm font-semibold text-white">Google Drive & Dual-Workbook Sync</h3>
            <div>
              Tracker &amp; QA Reports Synced: <strong>{current.tracker_synced ? "YES (Tracker + QA Reports)" : "NO"}</strong>
            </div>
            <div>
              Drive Folder (<code>job_applications/</code>):{" "}
              {current.drive_folder_url ? (
                <a href={current.drive_folder_url} target="_blank" rel="noreferrer" className="text-sky-400 underline">
                  {current.drive_folder_url} <ExternalLink className="inline h-3 w-3" />
                </a>
              ) : (
                "Pending sync (auto-runs on >= 7.0 pass)"
              )}
            </div>
            <div className="text-slate-400">CV URL: {current.drive_cv_url || "-"}</div>
            <div className="text-slate-400">Cover Letter URL: {current.drive_cl_url || "-"}</div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-2">
            <h3 className="text-sm font-semibold text-white">Human-in-the-Loop Prefill Helper</h3>
            <p className="text-slate-400">
              Hard safety guardrail: <code>allow_submit = false</code>. Prefill populates fields and attaches local{" "}
              <code>.docx</code> files inside an isolated <code>ego-lite</code> Space, then pauses for your manual Submit.
            </p>
            {prefillResult && (
              <pre className="rounded-lg bg-slate-950 p-3 font-mono text-[11px] text-emerald-300">
                {JSON.stringify(prefillResult, null, 2)}
              </pre>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
