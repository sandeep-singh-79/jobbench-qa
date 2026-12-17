import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckSquare, Loader2, Play, Square } from "lucide-react";
import { BatchRunItem, BatchRunSnapshot, BulkPhaseBPayload, JobRecord } from "../api";
import { BadgeTone, StatusBadge } from "./StatusBadge";

const ELIGIBLE_STATUSES = new Set(["approved", "drafted", "review_failed", "ready_to_sync"]);
const TERMINAL_ITEM_STATES = new Set(["passed", "review_failed", "budget_stopped", "halted", "failed"]);

type Readiness = "ready" | "thin_jd" | "already_passed";

function assessReadiness(job: JobRecord): Readiness {
  const hasDocs = Boolean(job.cv_path && job.cover_letter_path);
  if ((job.status === "ready_to_sync" || job.status === "synced") && hasDocs) {
    return "already_passed";
  }
  const ver = (job.verification_status || "").toLowerCase();
  const jdLen = (job.jd_text || "").trim().length;
  if (ver.includes("login-gated") || ver.includes("unverified") || jdLen < 80) {
    return "thin_jd";
  }
  return "ready";
}

function itemBadge(item: BatchRunItem): { tone: BadgeTone; label: string } {
  switch (item.state) {
    case "passed":
      return { tone: "success", label: item.score !== null ? `PASSED ${item.score.toFixed(1)}/10` : "GENERATED" };
    case "review_failed":
      return {
        tone: "warning",
        label: item.score !== null ? `NEEDS REVISION ${item.score.toFixed(1)}/10` : "NEEDS REVISION",
      };
    case "budget_stopped":
    case "failed":
    case "halted":
      return { tone: "danger", label: item.state.toUpperCase() };
    case "generating":
    case "reviewing":
    case "syncing":
      return { tone: "info", label: `${item.state.toUpperCase()}...` };
    default:
      return { tone: "neutral", label: "QUEUED" };
  }
}

interface BatchPhaseBPanelProps {
  jobs: JobRecord[];
  archetypes: string[];
  budget?: any;
  defaultStages: "generate_and_review" | "generate_only" | "review_only";
  preselectedJobIds: number[];
  batchRun: BatchRunSnapshot | null;
  batchBusy: boolean;
  batchError: string;
  isBatchActive: boolean;
  onStartBatch: (payload: BulkPhaseBPayload) => Promise<void>;
  onCancelBatch: () => Promise<void>;
  onInspectJob: (jobId: number, targetTab: number) => void;
  defaultInspectTab: number;
}

export const BatchPhaseBPanel: React.FC<BatchPhaseBPanelProps> = ({
  jobs,
  archetypes,
  budget,
  defaultStages,
  preselectedJobIds,
  batchRun,
  batchBusy,
  batchError,
  isBatchActive,
  onStartBatch,
  onCancelBatch,
  onInspectJob,
  defaultInspectTab,
}) => {
  const eligibleJobs = useMemo(
    () =>
      jobs.filter((j) => ELIGIBLE_STATUSES.has(j.status) || preselectedJobIds.includes(j.id)),
    [jobs, preselectedJobIds]
  );

  const [stages, setStages] = useState<"generate_and_review" | "generate_only" | "review_only">(defaultStages);
  const [autoRevise, setAutoRevise] = useState(true);
  const [auditOnly, setAuditOnly] = useState(false);
  const [autoSync, setAutoSync] = useState(true);
  const [forceRegenerate, setForceRegenerate] = useState(false);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [archetypeOverrides, setArchetypeOverrides] = useState<Record<number, string>>({});

  useEffect(() => {
    setStages(defaultStages);
  }, [defaultStages]);

  useEffect(() => {
    if (preselectedJobIds.length > 0) {
      setSelectedIds(preselectedJobIds.slice(0, 10));
      return;
    }
    const defaults = eligibleJobs
      .filter((j) => assessReadiness(j) === "ready")
      .slice(0, 10)
      .map((j) => j.id);
    setSelectedIds(defaults);
  }, [eligibleJobs, preselectedJobIds]);

  const toggleId = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length < 10 ? [...prev, id] : prev
    );
  };

  const selectAllReady = () => {
    setSelectedIds(
      eligibleJobs
        .filter((j) => assessReadiness(j) === "ready")
        .slice(0, 10)
        .map((j) => j.id)
    );
  };

  const thinCount = eligibleJobs.filter((j) => assessReadiness(j) === "thin_jd").length;
  const estLow = selectedIds.length * (stages === "generate_only" ? 1 : 2);
  const estHigh = selectedIds.length * (stages === "generate_only" ? 1 : autoRevise ? 5 : 2);

  const batchItems = batchRun?.items || [];
  const doneCount = batchItems.filter((it) => TERMINAL_ITEM_STATES.has(it.state)).length;
  const passedCount = batchItems.filter((it) => it.state === "passed").length;
  const failedGateCount = batchItems.filter((it) => it.state === "review_failed").length;
  const pct = batchItems.length ? Math.round((doneCount / batchItems.length) * 100) : 0;

  return (
    <div className="space-y-6">
      {/* Controls & Guardrails Card */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-white">
              Batch Phase B1 + B2 Pre-Flight Queue
            </h3>
            <p className="mt-0.5 text-slate-400">
              Max 10 jobs per batch • Sequential runner preserves Google Sheets &amp; SQLite consistency.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {budget && (
              <span className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-200">
                Daily Spend: ${Number(budget.daily_usd || 0).toFixed(2)} / ${Number(budget.daily_cap || 0).toFixed(2)}
              </span>
            )}
            {isBatchActive ? (
              <button
                type="button"
                disabled={batchBusy}
                onClick={onCancelBatch}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-700/70 bg-rose-950/70 px-3.5 py-2 font-semibold text-rose-200 hover:bg-rose-900/70 disabled:opacity-50"
              >
                <Square className="h-3.5 w-3.5" /> Stop After Current
              </button>
            ) : (
              <button
                type="button"
                disabled={batchBusy || selectedIds.length === 0}
                onClick={() => {
                  const isAuditOnly = stages === "review_only" && auditOnly;
                  const canReviseOrSync = stages !== "generate_only" && !isAuditOnly;
                  onStartBatch({
                    job_ids: selectedIds,
                    stages,
                    auto_revise: canReviseOrSync ? autoRevise : false,
                    audit_only: isAuditOnly,
                    auto_sync: canReviseOrSync ? autoSync : false,
                    archetype_overrides: archetypeOverrides,
                    force_regenerate: forceRegenerate,
                  });
                }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" /> Start Batch ({selectedIds.length} jobs)
              </button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3 rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
          <label className="space-y-1">
            <span className="text-slate-400">Pipeline Scope</span>
            <select
              value={stages}
              disabled={isBatchActive}
              onChange={(e) => setStages(e.target.value as any)}
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
            >
              <option value="generate_and_review">B1 Generate + B2 Red-Team Gate</option>
              <option value="generate_only">B1 Generate Only (Staging + Drive)</option>
              <option value="review_only">B2 Red-Team Gate Only (Existing / Drive Docs)</option>
            </select>
          </label>
          <div className="flex flex-col justify-center gap-1.5">
            <label className="inline-flex items-center gap-2 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={autoRevise}
                disabled={isBatchActive || stages === "generate_only" || (stages === "review_only" && auditOnly)}
                onChange={(e) => setAutoRevise(e.target.checked)}
                className="accent-indigo-500"
              />
              <span>Auto-Revise on &lt; 7.0 (Advisor + Loop 2)</span>
            </label>
            <label className="inline-flex items-center gap-2 cursor-pointer text-slate-300">
              <input
                type="checkbox"
                checked={autoSync}
                disabled={isBatchActive || stages === "generate_only" || (stages === "review_only" && auditOnly)}
                onChange={(e) => setAutoSync(e.target.checked)}
                className="accent-indigo-500"
              />
              <span>Auto-Sync Passed to Drive &amp; Sheets</span>
            </label>
            {stages === "review_only" ? (
              <label className="inline-flex items-center gap-2 cursor-pointer text-slate-300">
                <input
                  type="checkbox"
                  checked={auditOnly}
                  disabled={isBatchActive}
                  onChange={(e) => setAuditOnly(e.target.checked)}
                  className="accent-indigo-500"
                />
                <span>Audit-Only (Preserve Drive/CV)</span>
              </label>
            ) : (
              <label className="inline-flex items-center gap-2 cursor-pointer text-slate-300">
                <input
                  type="checkbox"
                  checked={forceRegenerate}
                  disabled={isBatchActive}
                  onChange={(e) => setForceRegenerate(e.target.checked)}
                  className="accent-indigo-500"
                />
                <span>Force Regenerate Already-Passed Jobs</span>
              </label>
            )}
          </div>
          <div className="flex flex-col justify-center gap-1 rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Est. LLM Calls</span>
              <span className="font-mono font-semibold text-white">
                {selectedIds.length ? `${estLow}–${estHigh} calls` : "0 calls"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Thin-JD Guard</span>
              <span className={thinCount > 0 ? "font-mono text-amber-300" : "font-mono text-emerald-300"}>
                {thinCount > 0 ? `${thinCount} thin/login-gated` : "All JDs ready"}
              </span>
            </div>
          </div>
        </div>

        {batchError && (
          <div className="rounded-lg border border-rose-800/60 bg-rose-950/40 px-3 py-2 text-rose-200">
            {batchError}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold text-slate-200">
            Eligible Approved / In-Prep Jobs ({eligibleJobs.length})
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={isBatchActive}
              onClick={selectAllReady}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-200 hover:bg-slate-800 disabled:opacity-50"
            >
              <CheckSquare className="h-3 w-3" /> Select All Ready
            </button>
            <button
              type="button"
              disabled={isBatchActive}
              onClick={() => setSelectedIds([])}
              className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-400 hover:bg-slate-800 disabled:opacity-50"
            >
              Clear
            </button>
          </div>
        </div>

        {eligibleJobs.length === 0 ? (
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-slate-400">
            No approved or in-prep jobs in queue yet. Approve roles in Tab 1 (Phase A: Discovery) first.
          </div>
        ) : (
          <div className="max-h-72 space-y-2 overflow-auto pr-1">
            {eligibleJobs.map((job) => {
              const readiness = assessReadiness(job);
              const checked = selectedIds.includes(job.id);
              return (
                <div
                  key={job.id}
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 ${
                    checked ? "" : "opacity-75"
                  }`}
                >
                  <label className="flex items-center gap-3 cursor-pointer min-w-0 flex-1">
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={isBatchActive}
                      onChange={() => toggleId(job.id)}
                      className="accent-indigo-500"
                    />
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-white">
                        <span className="mr-1.5 font-mono text-slate-400">#{job.id}</span>
                        {job.company} <span className="font-normal text-slate-400">— {job.title}</span>
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Fit {job.fit_score.toFixed(1)}/10 • Status: {job.status}
                        {readiness === "thin_jd" && (
                          <span className="ml-2 inline-flex items-center gap-1 text-amber-300">
                            <AlertTriangle className="h-3 w-3" /> Thin/login-gated JD
                          </span>
                        )}
                      </div>
                    </div>
                  </label>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <select
                      value={archetypeOverrides[job.id] ?? job.archetype ?? ""}
                      disabled={isBatchActive}
                      onChange={(e) =>
                        setArchetypeOverrides((prev) => ({ ...prev, [job.id]: e.target.value }))
                      }
                      className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-white"
                    >
                      {(archetypes || []).map((a) => (
                        <option key={a} value={a}>
                          {a}
                        </option>
                      ))}
                    </select>
                    {readiness === "ready" && <StatusBadge tone="success" label="JD READY" />}
                    {readiness === "thin_jd" && <StatusBadge tone="warning" label="THIN JD" />}
                    {readiness === "already_passed" && <StatusBadge tone="info" label="ALREADY PASSED" />}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Live Batch Execution Status Card */}
      {batchRun?.id && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                tone={
                  batchRun.status === "completed"
                    ? "success"
                    : batchRun.status === "running" || batchRun.status === "queued"
                      ? "info"
                      : "warning"
                }
                label={
                  <>
                    {isBatchActive && <Loader2 className="h-3 w-3 animate-spin" />}
                    Batch #{batchRun.id} • {batchRun.status.toUpperCase()}
                  </>
                }
              />
              <span className="font-mono text-slate-300">
                {doneCount} / {batchItems.length} done • {passedCount} Passed • {failedGateCount} Needs Revision
              </span>
            </div>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full border border-slate-800 bg-slate-950">
            <div className="h-full bg-indigo-500 transition-all duration-300" style={{ width: `${pct}%` }} />
          </div>

          <div className="space-y-2">
            {batchItems.map((item) => {
              const badge = itemBadge(item);
              const canInspect = TERMINAL_ITEM_STATES.has(item.state);
              return (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-white">
                      <span className="mr-1.5 font-mono text-slate-400">#{item.job_id}</span>
                      {item.company} <span className="font-normal text-slate-400">— {item.title}</span>
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-400">
                      {item.error ? <span className="text-rose-300">{item.error}</span> : item.stage_detail}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <StatusBadge tone={badge.tone} label={badge.label} />
                    {canInspect && (
                      <button
                        type="button"
                        onClick={() => onInspectJob(item.job_id, defaultInspectTab)}
                        className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] text-indigo-300 hover:bg-slate-800"
                      >
                        Inspect →
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
