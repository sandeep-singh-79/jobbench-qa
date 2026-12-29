import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Circle, Loader2 } from "lucide-react";
import { api, BulkPhaseBPayload, JobRecord, StepRunRecord } from "./api";
import { useBatchRunner } from "./hooks/useBatchRunner";
import { DashboardTab } from "./tabs/DashboardTab";
import { DiscoveryTab } from "./tabs/DiscoveryTab";
import { CvStudioTab } from "./tabs/CvStudioTab";
import { RedTeamTab } from "./tabs/RedTeamTab";
import { SyncPrefillTab } from "./tabs/SyncPrefillTab";
import { ConfigTab } from "./tabs/ConfigTab";

const TABS = [
  "Dashboard & Today",
  "Phase A: Discovery",
  "Phase B1: CV Studio",
  "Phase B2: Recruiter Gate",
  "Phase C: Sync & Prefill",
  "Config & Permissions",
];

type StageKey = "discover" | "approve" | "generate" | "review" | "sync" | "prefill";
type StageStatus = "idle" | "running" | "done" | "error";

const STAGE_LABELS: { key: StageKey; label: string }[] = [
  { key: "discover", label: "Phase A: Discover" },
  { key: "approve", label: "Approval" },
  { key: "generate", label: "Phase B1: CV Studio" },
  { key: "review", label: "Phase B2: Red-Team" },
  { key: "sync", label: "Phase C1: Drive & Sheets" },
  { key: "prefill", label: "Phase C2: Prefill" },
];

const INITIAL_STAGES: Record<StageKey, StageStatus> = {
  discover: "idle",
  approve: "idle",
  generate: "idle",
  review: "idle",
  sync: "idle",
  prefill: "idle",
};

function formatVaultToast(prefix: string, res: any): string {
  const migPortals = res?.vault_status?.migrated_legacy_count ?? 0;
  const migProviders = res?.vault_status?.migrated_provider_count ?? 0;
  const parts = [
    migPortals ? `${migPortals} portal entry` : "",
    migProviders ? `${migProviders} .env API key` : "",
  ].filter(Boolean);
  return `${prefix}${parts.length ? ` (migrated ${parts.join(" & ")})` : ""}.`;
}

export default function App() {
  const [activeTab, setActiveTab] = useState(0);
  const [dashboard, setDashboard] = useState<any>(null);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [discoveryPreset, setDiscoveryPreset] = useState<{
    bucket?: "open" | "applied" | "discarded";
    appliedDateFilter?: string;
    sortBy?: "priority" | "latest_discovered" | "earliest_expiry" | "highest_fit" | "latest_applied" | "oldest_applied";
    key: number;
  } | null>(null);
  const [jobDetail, setJobDetail] = useState<any>(null);
  const [config, setConfig] = useState<any>(null);
  const [permissions, setPermissions] = useState<any[]>([]);
  const [prefillResult, setPrefillResult] = useState<any>(null);
  const [activity, setActivity] = useState<StepRunRecord[]>([]);
  const [stages, setStages] = useState<Record<StageKey, StageStatus>>(INITIAL_STAGES);
  const [activeStageMsg, setActiveStageMsg] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string>("");
  const [phaseBMode, setPhaseBMode] = useState<"single" | "batch">("single");
  const [preselectedBatchIds, setPreselectedBatchIds] = useState<number[]>([]);

  const loadAll = useCallback(async () => {
    const [d, j, c, p, act] = await Promise.all([
      api.getDashboard(),
      api.getJobs(),
      api.getConfig(),
      api.getPermissions(),
      api.getActivity(8),
    ]);
    setDashboard(d);
    setJobs(j.jobs);
    setConfig(c);
    setPermissions(p.matrix);
    setActivity(act.step_runs || []);
    if (j.jobs.length > 0 && selectedJobId === null) {
      setSelectedJobId(j.jobs[0].id);
    }
  }, [selectedJobId]);

  useEffect(() => {
    loadAll().catch((e) => setToast(String(e)));
  }, [loadAll]);

  const {
    batchRun,
    batchBusy,
    batchError,
    isBatchActive,
    startBatch,
    cancelBatch,
  } = useBatchRunner(async (snap) => {
    await loadAll();
    if (selectedJobId !== null) {
      api.getJobDetail(selectedJobId).then(setJobDetail).catch(() => {});
    }
    const passed = (snap.items || []).filter((it) => it.state === "passed").length;
    setToast(`Batch #${snap.id} ${snap.status}: ${passed}/${snap.items.length} passed.`);
  });

  const handleStartBatch = async (payload: BulkPhaseBPayload) => {
    try {
      const snap = await startBatch(payload);
      setToast(`Batch #${snap.id} started (${payload.job_ids.length} jobs).`);
    } catch (err: any) {
      setToast(`Error: ${err?.message || err}`);
    }
  };

  const handleQueueBatchFromDiscovery = async (jobIds: number[], targetTab: number) => {
    setBusy(true);
    setToast("");
    try {
      const unapproved = jobIds.filter((id) => jobs.find((j) => j.id === id)?.status === "discovered");
      for (const id of unapproved) {
        await api.decision(id, "approve");
      }
      if (unapproved.length > 0) {
        await loadAll();
      }
      setPreselectedBatchIds(jobIds);
      setPhaseBMode("batch");
      setActiveTab(targetTab);
    } catch (err: any) {
      setToast(`Error: ${err?.message || err}`);
    } finally {
      setBusy(false);
    }
  };

  const handleInspectBatchJob = (jobId: number, targetTab: number) => {
    setSelectedJobId(jobId);
    setPhaseBMode("single");
    setActiveTab(targetTab);
  };

  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => {
      api.getActivity(8).then((res) => setActivity(res.step_runs || [])).catch(() => {});
    }, 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  useEffect(() => {
    if (selectedJobId !== null) {
      api.getJobDetail(selectedJobId).then(setJobDetail).catch(() => {});
    }
  }, [selectedJobId]);

  const setStage = (key: StageKey, status: StageStatus) => {
    setStages((prev) => ({ ...prev, [key]: status }));
  };

  const runAction = async (
    fn: () => Promise<string | void>,
    label: string,
    stageKey?: StageKey,
    resetAllStages = false
  ) => {
    setBusy(true);
    setToast("");
    if (resetAllStages) {
      setStages(INITIAL_STAGES);
    }
    if (stageKey) {
      setStage(stageKey, "running");
      setActiveStageMsg(`Running ${STAGE_LABELS.find((s) => s.key === stageKey)?.label || stageKey}...`);
    }
    try {
      const customToast = await fn();
      if (stageKey) {
        setStage(stageKey, "done");
      }
      await loadAll();
      if (selectedJobId !== null) {
        const detail = await api.getJobDetail(selectedJobId);
        setJobDetail(detail);
      }
      setActiveStageMsg("");
      setToast(typeof customToast === "string" && customToast ? customToast : label);
    } catch (err: any) {
      if (stageKey) {
        setStage(stageKey, "error");
      }
      setActiveStageMsg("");
      setToast(`Error: ${err.message || err}`);
    } finally {
      setBusy(false);
    }
  };

  const runFullWithLiveStages = async (payload: Record<string, unknown>) => {
    setBusy(true);
    setToast("");
    setStages({ ...INITIAL_STAGES, discover: "running" });
    setActiveStageMsg("Phase A: Scraping, deduplicating & scoring...");
    let currentKey: StageKey = "discover";
    try {
      const disc = await api.discover(payload);
      const jid = Number(disc.job_id);
      setSelectedJobId(jid);
      setStage("discover", "done");

      currentKey = "approve";
      setStage("approve", "running");
      setActiveStageMsg(`Approving job #${jid} for Phase B prep...`);
      await api.decision(jid, "approve");
      setStage("approve", "done");

      currentKey = "generate";
      setStage("generate", "running");
      setActiveStageMsg("Phase B1: Building tailored .docx CV & Cover Letter...");
      await api.generate(jid);
      setStage("generate", "done");

      currentKey = "review";
      setStage("review", "running");
      setActiveStageMsg("Phase B2: Running read-only Recruiter Red-Team Gate...");
      const rev = await api.review(jid, true);
      setStage("review", rev.passed ? "done" : "error");

      if (rev.passed) {
        currentKey = "sync";
        setStage("sync", "running");
        setActiveStageMsg("Phase C1: Syncing to Drive, Tracker & QA Reports...");
        if (!rev.auto_sync) {
          await api.sync(jid);
        }
        setStage("sync", "done");
      }

      await loadAll();
      const detail = await api.getJobDetail(jid);
      setJobDetail(detail);
      setActiveStageMsg("");
      setToast(
        rev.passed
          ? `Full pipeline complete for job #${jid} (Red-Team ${rev.final_score}/10, synced).`
          : `Pipeline paused after Red-Team (${rev.final_score}/10 < threshold).`
      );
    } catch (err: any) {
      setStage(currentKey, "error");
      setActiveStageMsg("");
      setToast(`Error: ${err.message || err}`);
    } finally {
      setBusy(false);
    }
  };

  const showStageBar =
    busy || Object.values(stages).some((st) => st !== "idle");

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div>
            <h1 className="text-lg font-bold tracking-tight text-white">{config?.app?.name || "Jobboard QA"}</h1>
            <p className="text-xs text-slate-400">
              Cross-CLI Pipeline Console • Worker + Frontier Advisor • Least-Privilege Enforced
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {isBatchActive && batchRun && (
              <button
                type="button"
                onClick={() => {
                  setPhaseBMode("batch");
                  setActiveTab(activeTab === 3 ? 3 : 2);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-950/70 px-3 py-1.5 text-xs text-sky-200 hover:bg-sky-900/70"
              >
                <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-400" />
                Batch #{batchRun.id}:{" "}
                {
                  batchRun.items.filter((it) =>
                    ["passed", "review_failed", "budget_stopped", "halted", "failed"].includes(it.state)
                  ).length
                }
                /{batchRun.items.length}
              </button>
            )}
            {activeStageMsg && (
              <div className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-950/70 px-3 py-1.5 text-xs text-indigo-200">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-400" />
                {activeStageMsg}
              </div>
            )}
            {toast && (
              <div className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200">
                {toast}
              </div>
            )}
          </div>
        </div>

        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-6">
          {TABS.map((label, idx) => (
            <button
              key={label}
              onClick={() => setActiveTab(idx)}
              className={`border-b-2 px-4 py-2.5 text-xs font-medium whitespace-nowrap transition ${
                activeTab === idx
                  ? "border-indigo-500 text-white"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </nav>

        {/* Live Stage Progress Strip visible across all tabs */}
        {showStageBar && (
          <div className="border-t border-slate-800/80 bg-slate-950/80">
            <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-2 px-6 py-2 text-[11px]">
              <span className="font-semibold text-slate-400 mr-1">Live Pipeline:</span>
              {STAGE_LABELS.map((item) => {
                const st = stages[item.key];
                return (
                  <span
                    key={item.key}
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-medium ${
                      st === "running"
                        ? "bg-indigo-950 text-indigo-300 ring-1 ring-indigo-500/50"
                        : st === "done"
                          ? "bg-emerald-950/80 text-emerald-300"
                          : st === "error"
                            ? "bg-rose-950 text-rose-300"
                            : "bg-slate-900 text-slate-500"
                    }`}
                  >
                    {st === "running" && <Loader2 className="h-3 w-3 animate-spin" />}
                    {st === "done" && <CheckCircle2 className="h-3 w-3" />}
                    {st === "error" && <AlertCircle className="h-3 w-3" />}
                    {st === "idle" && <Circle className="h-2.5 w-2.5" />}
                    {item.label}
                  </span>
                );
              })}
            </div>
          </div>
        )}
      </header>

      <main className="mx-auto max-w-7xl p-6 space-y-6">
        {activeTab === 0 && (
          <>
            <DashboardTab
              dashboard={dashboard}
              busy={busy}
              onRefresh={() => runAction(async () => {}, "Dashboard refreshed.")}
              onPullFromDrive={() =>
                runAction(
                  async () => {
                    const res = await api.pullFromDrive();
                    const extras: string[] = [];
                    if (res.artifacts_synced) extras.push(`${res.artifacts_synced} doc folders staged`);
                    if (res.merged_duplicates) extras.push(`${res.merged_duplicates} duplicates merged`);
                    const suffix = extras.length ? ` (${extras.join(", ")})` : "";
                    return `Pulled ${res.imported ?? 0} new / ${res.updated ?? 0} updated jobs from Google Drive${suffix}.`;
                  },
                  "Pulled historical data from Google Drive.",
                  "sync",
                  true
                )
              }
              onRunQuickSample={() =>
                runAction(
                  async () => {
                    const res = await api.discover({ portal: "direct_ats" });
                    setSelectedJobId(res.job_id);
                  },
                  "Phase A Discovery completed.",
                  "discover",
                  true
                )
              }
              onRunFullSample={() => runFullWithLiveStages({ portal: "direct_ats" })}
              onNavigateTab={(tab, jid) => {
                if (jid !== undefined) setSelectedJobId(jid);
                setActiveTab(tab);
              }}
              onOpenDiscoveryPreset={(preset) => {
                setDiscoveryPreset({ ...preset, key: Date.now() });
                setActiveTab(1);
              }}
            />
            {activity.length > 0 && (
              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs">
                <div className="mb-2 font-semibold text-white">Recent Stage Activity Trail</div>
                <div className="space-y-1">
                  {activity.map((act) => (
                    <div
                      key={act.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded bg-slate-950/60 px-3 py-1.5"
                    >
                      <div>
                        <span className="font-mono font-semibold text-indigo-300">{act.step}</span>
                        <span className="ml-2 text-slate-300">
                          {act.company ? `${act.company} — ` : ""}
                          {act.summary}
                        </span>
                      </div>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          act.status === "ok" ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"
                        }`}
                      >
                        {act.status}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}

        {activeTab === 1 && (
          <DiscoveryTab
            jobs={jobs}
            portals={config?.portals || {}}
            atsDirectOnlyDiscovery={Boolean(config?.app?.ats_direct_only_discovery)}
            dailySchedule={dashboard?.daily_schedule}
            preset={discoveryPreset}
            busy={busy}
            onDiscover={(payload) =>
              runAction(
                async () => {
                  const res = await api.discover(payload);
                  setSelectedJobId(res.job_id);
                  const source = String(res.discovery_source || "native");
                  const mcp = res.mcp_run || {};
                  if (source.startsWith("mcp:")) {
                    return `Phase A Discovery completed via ${source} [${String(mcp.status || "ok")}] in ${
                      Number(mcp.latency_ms || 0) || 0
                    }ms.`;
                  }
                  if (mcp.used) {
                    return `Phase A Discovery completed via native fallback (${String(mcp.status || "unknown")}): ${String(
                      mcp.message || "MCP path did not succeed"
                    )}.`;
                  }
                  return `Phase A Discovery completed (source: ${source}).`;
                },
                "Phase A Discovery completed.",
                "discover",
                true
              )
            }
            onDiscoverBatch={(rawFindings, logToReports) =>
              runAction(
                async () => {
                  const res = await api.discoverBatch(rawFindings, logToReports);
                  if (res.jobs?.[0]?.job_id) setSelectedJobId(res.jobs[0].job_id);
                  return `Batch imported ${res.processed ?? 0} roles (${res.new_imported ?? 0} new)${
                    res.reports_log ? ` & logged ${res.reports_log.logged_count} to QA Reports` : ""
                  }.`;
                },
                "Batch Gemini findings imported.",
                "discover",
                true
              )
            }
            onDailyScan={(logToReports, lookbackHours) =>
              runAction(
                async () => {
                  const res = await api.dailyScan({
                    log_to_reports: logToReports,
                    lookback_hours: lookbackHours || undefined,
                  });
                  return `Daily scan (${res.lookback_hours}h): ${res.processed} checked, ${res.new_imported} new across ${res.portals_scanned} portals.`;
                },
                "Daily multi-portal scan completed.",
                "discover",
                true
              )
            }
            onPullFromDrive={() =>
              runAction(
                async () => {
                  const res = await api.pullFromDrive();
                  const extras: string[] = [];
                  if (res.artifacts_synced) extras.push(`${res.artifacts_synced} doc folders staged`);
                  if (res.merged_duplicates) extras.push(`${res.merged_duplicates} duplicates merged`);
                  const suffix = extras.length ? ` (${extras.join(", ")})` : "";
                  return `Pulled ${res.imported ?? 0} new / ${res.updated ?? 0} updated jobs from Google Sheets${suffix}.`;
                },
                "Pulled latest Google Sheets data.",
                "sync",
                true
              )
            }
            onLogReports={(jobIds) =>
              runAction(
                async () => {
                  const res = await api.logReports(jobIds);
                  return `Logged ${res.logged_count ?? 0} surfaced jobs to QA Leadership Reports.`;
                },
                "Logged surfaced jobs to QA Reports.",
                "sync"
              )
            }
            onDecision={(id, action) =>
              runAction(
                async () => {
                  await api.decision(id, action);
                },
                `Job #${id} marked ${action}.`,
                action === "approve" ? "approve" : undefined
              )
            }
            onFetchJd={(id) =>
              runAction(
                async () => {
                  const res = await api.fetchJobJd(id);
                  return `Fetched live job description (${res.jd_length ?? 0} chars) via ${res.driver_used}.`;
                },
                `Fetched live job description for job #${id}.`,
                "discover"
              )
            }
            onSelectJob={(id, tab) => {
              setSelectedJobId(id);
              setPhaseBMode("single");
              setActiveTab(tab);
            }}
            onQueueBatchPhaseB={handleQueueBatchFromDiscovery}
          />
        )}

        {activeTab === 2 && (
          <CvStudioTab
            jobs={jobs}
            selectedJobId={selectedJobId}
            jobDetail={jobDetail}
            archetypes={config?.candidate?.archetypes || []}
            budget={dashboard?.budget}
            phaseBMode={phaseBMode}
            onChangePhaseBMode={setPhaseBMode}
            preselectedBatchIds={preselectedBatchIds}
            batchRun={batchRun}
            batchBusy={batchBusy}
            batchError={batchError}
            isBatchActive={isBatchActive}
            onStartBatch={handleStartBatch}
            onCancelBatch={cancelBatch}
            onSelectJobId={setSelectedJobId}
            onInspectBatchJob={handleInspectBatchJob}
            busy={busy}
            onGenerate={(id, arch) =>
              runAction(
                async () => {
                  const res = await api.generate(id, arch);
                  if (res?.uploads?.synced) {
                    return `Generated .docx for job #${id} in staging/ and saved to Google Drive.`;
                  }
                  if (res?.uploads?.error) {
                    return `Generated .docx for job #${id} in staging/ (Drive upload deferred: ${res.uploads.error}).`;
                  }
                  return `Generated staged .docx artifacts for job #${id}.`;
                },
                `Generated staged .docx artifacts for job #${id}.`,
                "generate"
              )
            }
          />
        )}

        {activeTab === 3 && (
          <RedTeamTab
            jobs={jobs}
            selectedJobId={selectedJobId}
            jobDetail={jobDetail}
            archetypes={config?.candidate?.archetypes || []}
            budget={dashboard?.budget}
            phaseBMode={phaseBMode}
            onChangePhaseBMode={setPhaseBMode}
            preselectedBatchIds={preselectedBatchIds}
            batchRun={batchRun}
            batchBusy={batchBusy}
            batchError={batchError}
            isBatchActive={isBatchActive}
            onStartBatch={handleStartBatch}
            onCancelBatch={cancelBatch}
            onSelectJobId={setSelectedJobId}
            onInspectBatchJob={handleInspectBatchJob}
            busy={busy}
            onFetchDriveDocs={(id) =>
              runAction(
                async () => {
                  const res = await api.fetchDriveDocs(id);
                  return `Fetched ${(res.downloaded_files || []).join(", ")} from Google Drive into staging/.`;
                },
                `Fetched Drive documents for job #${id}.`,
                "generate"
              )
            }
            onReview={(id, auditOnly) =>
              runAction(
                async () => {
                  const res = await api.review(id, !auditOnly, auditOnly);
                  if (res.auto_sync) {
                    setStage("sync", "done");
                  }
                  return `Red-Team Gate (${res.passed ? "PASSED" : "NEEDS REVISION"} — ${res.final_score}/10)${
                    res.fetched_from_drive ? " [auto-fetched from Drive]" : ""
                  }.`;
                },
                `Recruiter Red-Team Gate completed for job #${id}.`,
                "review"
              )
            }
          />
        )}

        {activeTab === 4 && (
          <SyncPrefillTab
            jobs={jobs}
            selectedJobId={selectedJobId}
            onSelectJobId={setSelectedJobId}
            prefillResult={prefillResult}
            busy={busy}
            onSync={(id) =>
              runAction(
                async () => {
                  await api.sync(id);
                },
                `Synced job #${id} to Google Drive, Tracker & QA Reports.`,
                "sync"
              )
            }
            onPrefill={(id) =>
              runAction(
                async () => {
                  const res = await api.prefill(id);
                  setPrefillResult(res);
                },
                `Prefill ready for job #${id} (paused before Submit).`,
                "prefill"
              )
            }
            onMarkApplied={(id) =>
              runAction(
                async () => {
                  await api.decision(id, "mark_applied");
                },
                `Job #${id} marked Applied & synced to Google Sheets.`,
                "sync"
              )
            }
          />
        )}

        {activeTab === 5 && (
          <ConfigTab
            config={config}
            permissions={permissions}
            busy={busy}
            onSaveThresholds={(payload) =>
              runAction(async () => {
                await api.updateThresholds(payload);
              }, "Thresholds saved to config.yaml.")
            }
            onSaveCredentials={(portal, email, password, passphrase, rememberInKeyring) =>
              runAction(async () => {
                await api.saveCredentials(portal, email, password, passphrase, rememberInKeyring);
              }, `Saved encrypted local credentials for ${portal} (chmod 600).`)
            }
            onSetupVault={(passphrase, currentPassphrase, rememberInKeyring) =>
              runAction(async () => {
                const res = await api.setupVault(passphrase, currentPassphrase, rememberInKeyring);
                return formatVaultToast("Encrypted vault ready", res);
              }, "Encrypted vault configured.")
            }
            onUnlockVault={(passphrase, rememberInKeyring) =>
              runAction(async () => {
                const res = await api.unlockVault(passphrase, rememberInKeyring);
                return formatVaultToast("Encrypted vault unlocked", res);
              }, "Encrypted vault unlocked.")
            }
            onLockVault={(clearKeyringSlot) =>
              runAction(async () => {
                await api.lockVault(clearKeyringSlot);
              }, clearKeyringSlot ? "Vault locked and OS Keychain slot cleared." : "Vault locked in memory.")
            }
            onTestCredentials={async (portal) => {
              let result: any = null;
              await runAction(async () => {
                result = await api.testCredentials(portal);
                return `${portal} sign-in test [${result.status}]: ${result.message}`;
              }, `Tested credentials for ${portal}.`);
              return result;
            }}
            onDeleteCredentials={(portal) =>
              runAction(async () => {
                await api.deleteCredentials(portal);
              }, `Cleared local credentials for ${portal}.`)
            }
            onSaveProviderKey={(provider, apiKey, passphrase, rememberInKeyring) =>
              runAction(async () => {
                const res = await api.saveProviderKey(provider, apiKey, passphrase, rememberInKeyring);
                const target = res?.stored_in || "credentials.local.enc";
                return target === ".env"
                  ? `Saved API key for ${provider} in local .env (chmod 600).`
                  : `Saved API key for ${provider} in encrypted vault (${target}).`;
              }, `Saved API key for ${provider}.`)
            }
            onDeleteProviderKey={(provider) =>
              runAction(async () => {
                await api.deleteProviderKey(provider);
              }, `Cleared API key for ${provider} from encrypted vault and local .env.`)
            }
            onTestProviderKey={async (provider) => {
              let result: any = null;
              await runAction(async () => {
                result = await api.testProviderKey(provider);
                return `${provider} check [${result.status}]: ${result.message}`;
              }, `Verified provider ${provider}.`);
              return result;
            }}
            onUpsertPortal={(payload) =>
              runAction(async () => {
                await api.upsertPortal(payload);
              }, `Saved portal '${String(payload.name)}' to config.yaml.`)
            }
            onDeletePortal={(portal) =>
              runAction(async () => {
                await api.deletePortal(portal);
              }, `Removed portal '${portal}' from config.yaml.`)
            }
            onUpsertMcpServer={async (payload) => {
              setBusy(true);
              setToast("");
              try {
                const res = await api.upsertMcpServer(payload);
                await loadAll();
                if (selectedJobId !== null) {
                  api.getJobDetail(selectedJobId).then(setJobDetail).catch(() => {});
                }
                const mode = res?.mode === "updated" ? "Updated" : "Created";
                setToast(`${mode} MCP server '${String(payload.id)}' in config.yaml.`);
                return true;
              } catch (err: any) {
                setToast(`Error: ${err.message || err}`);
                return false;
              } finally {
                setBusy(false);
              }
            }}
            onDeleteMcpServer={(serverId) =>
              runAction(async () => {
                await api.deleteMcpServer(serverId);
              }, `Removed MCP server '${serverId}' from config.yaml.`)
            }
            onTestMcpServer={async (serverId) => {
              let result: any = null;
              await runAction(async () => {
                result = await api.testMcpServer(serverId);
                return `${serverId} MCP test [${result.status}]: ${result.message}`;
              }, `Tested MCP server ${serverId}.`);
              return result;
            }}
            onSaveMcpEnvKey={(key, value, passphrase, rememberInKeyring) =>
              runAction(async () => {
                const res = await api.saveMcpEnvKey(key, value, passphrase, rememberInKeyring);
                const target = res?.stored_in || "credentials.local.enc";
                return target === ".env"
                  ? `Saved MCP env key ${key} in local .env (chmod 600).`
                  : `Saved MCP env key ${key} in encrypted vault (${target}).`;
              }, `Saved MCP env key ${key}.`)
            }
            onDeleteMcpEnvKey={(key) =>
              runAction(async () => {
                await api.deleteMcpEnvKey(key);
              }, `Deleted MCP env key ${key}.`)
            }
            onTestMcpEnvKey={async (key) => {
              let result: any = null;
              await runAction(async () => {
                result = await api.testMcpEnvKey(key);
                return `${key} check [${result.status}]: ${result.message}`;
              }, `Tested MCP env key ${key}.`);
              return result;
            }}
            onSetGoogleBackend={(backend) =>
              runAction(async () => {
                await api.setGoogleBackend(backend);
              }, `Google Drive/Sheets backend set to '${backend}'.`)
            }
            onStartGoogleOAuth={(payload) => api.startGoogleOAuth(payload)}
            onDisconnectGoogleOAuth={() =>
              runAction(async () => {
                await api.disconnectGoogleOAuth();
              }, "Disconnected Google OAuth credentials from vault.")
            }
            onRefreshConfig={loadAll}
          />
        )}
      </main>
    </div>
  );
}
