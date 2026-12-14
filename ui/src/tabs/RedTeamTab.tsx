import React from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { JobRecord, ReviewLoop } from "../api";

interface Props {
  jobs: JobRecord[];
  selectedJobId: number | null;
  jobDetail: any;
  onSelectJobId: (id: number) => void;
  onReview: (id: number) => Promise<void>;
  busy: boolean;
}

export const RedTeamTab: React.FC<Props> = ({
  jobs,
  selectedJobId,
  jobDetail,
  onSelectJobId,
  onReview,
  busy,
}) => {
  const loops: ReviewLoop[] = jobDetail?.review_loops || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <select
          value={selectedJobId ?? ""}
          onChange={(e) => onSelectJobId(Number(e.target.value))}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
        >
          <option value="" disabled>
            Select staged job...
          </option>
          {jobs.map((j) => (
            <option key={j.id} value={j.id}>
              #{j.id} — {j.company} ({j.title}) [{j.status}]
            </option>
          ))}
        </select>
        <button
          onClick={() => selectedJobId && onReview(selectedJobId)}
          disabled={busy || !selectedJobId}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          Re-Run Read-Only Red-Team Gate
        </button>
      </div>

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
