import React, { useState } from "react";
import { CloudDownload, ShieldAlert, ShieldCheck } from "lucide-react";
import { JobRecord, ReviewLoop } from "../api";
import { JobAutocomplete } from "../components/JobAutocomplete";

interface Props {
  jobs: JobRecord[];
  selectedJobId: number | null;
  jobDetail: any;
  onSelectJobId: (id: number) => void;
  onFetchDriveDocs: (id: number) => Promise<void>;
  onReview: (id: number, auditOnly: boolean) => Promise<void>;
  busy: boolean;
}

export const RedTeamTab: React.FC<Props> = ({
  jobs,
  selectedJobId,
  jobDetail,
  onSelectJobId,
  onFetchDriveDocs,
  onReview,
  busy,
}) => {
  const [auditOnly, setAuditOnly] = useState(true);
  const currentJob: JobRecord | undefined = jobDetail?.job || jobs.find((j) => j.id === selectedJobId);
  const loops: ReviewLoop[] = jobDetail?.review_loops || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <JobAutocomplete
          jobs={jobs}
          selectedJobId={selectedJobId}
          onSelectJobId={onSelectJobId}
          placeholder="Search job by company, title, #ID, or status..."
        />
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={auditOnly}
              onChange={(e) => setAuditOnly(e.target.checked)}
            />
            <span>Audit-Only (Preserve Drive/CV)</span>
          </label>
          <button
            type="button"
            onClick={() => selectedJobId && onFetchDriveDocs(selectedJobId)}
            disabled={busy || !selectedJobId}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-700/70 bg-sky-950/70 px-3 py-2 text-xs font-medium text-sky-200 hover:bg-sky-900/70 disabled:opacity-50"
          >
            <CloudDownload className="h-3.5 w-3.5" /> Fetch Docs from Drive
          </button>
          <button
            onClick={() => selectedJobId && onReview(selectedJobId, auditOnly)}
            disabled={busy || !selectedJobId}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {auditOnly ? "Run Audit-Only Red-Team Gate" : "Run Red-Team + Auto-Revise & Sync"}
          </button>
        </div>
      </div>

      {currentJob && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/40 px-4 py-2.5 text-xs text-slate-300 flex flex-wrap items-center justify-between gap-2">
          <div>
            Local Staged CV:{" "}
            <span className="font-mono text-slate-200">{currentJob.cv_path || "None (will auto-fetch from Drive on audit)"}</span>
          </div>
          {currentJob.drive_folder_url && (
            <a
              href={currentJob.drive_folder_url}
              target="_blank"
              rel="noreferrer"
              className="text-sky-400 underline"
            >
              Open Drive Folder
            </a>
          )}
        </div>
      )}

      {loops.length === 0 ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6 text-xs text-slate-400">
          No recruiter review loops recorded for this job yet.
        </div>
      ) : (
        <div className="space-y-4">
          {loops.map((loop) => (
            <div key={loop.id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  {loop.passed ? (
                    <ShieldCheck className="h-5 w-5 text-emerald-400" />
                  ) : (
                    <ShieldAlert className="h-5 w-5 text-amber-400" />
                  )}
                  <span className="text-sm font-semibold text-white">
                    Loop {loop.loop_number} — {loop.passed ? "PASSED (>= 7.0)" : "BELOW GATE (< 7.0)"}
                  </span>
                </div>
                <span className="text-xl font-bold text-white">{loop.score.toFixed(1)} / 10</span>
              </div>

              {loop.advisor_escalated && (
                <div className="mt-3 rounded-lg border border-purple-800/60 bg-purple-950/30 p-3 text-xs text-purple-200">
                  <strong>Frontier Advisor Escalation Trace:</strong>
                  <pre className="mt-1 whitespace-pre-wrap font-mono text-[11px]">{loop.advisor_notes}</pre>
                </div>
              )}

              <div className="mt-3">
                <div className="mb-1 text-xs font-semibold text-slate-400">Recruiter_Audit_Notes.md</div>
                <pre className="whitespace-pre-wrap rounded-lg bg-slate-950 p-3 text-xs text-slate-200">
                  {loop.audit_notes_md}
                </pre>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
