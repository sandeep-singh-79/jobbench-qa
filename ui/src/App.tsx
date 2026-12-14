import React, { useCallback, useEffect, useState } from "react";
import { api, JobRecord } from "./api";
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

export default function App() {
  const [activeTab, setActiveTab] = useState(0);
  const [dashboard, setDashboard] = useState<any>(null);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [jobDetail, setJobDetail] = useState<any>(null);
  const [config, setConfig] = useState<any>(null);
  const [permissions, setPermissions] = useState<any[]>([]);
  const [prefillResult, setPrefillResult] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string>("");

  const loadAll = useCallback(async () => {
    const [d, j, c, p] = await Promise.all([
      api.getDashboard(),
      api.getJobs(),
      api.getConfig(),
      api.getPermissions(),
    ]);
    setDashboard(d);
    setJobs(j.jobs);
    setConfig(c);
    setPermissions(p.matrix);
    if (j.jobs.length > 0 && selectedJobId === null) {
      setSelectedJobId(j.jobs[0].id);
    }
  }, [selectedJobId]);

  useEffect(() => {
    loadAll().catch((e) => setToast(String(e)));
  }, [loadAll]);

  useEffect(() => {
    if (selectedJobId !== null) {
      api.getJobDetail(selectedJobId).then(setJobDetail).catch(() => {});
    }
  }, [selectedJobId]);

  const runAction = async (fn: () => Promise<void>, label: string) => {
    setBusy(true);
    setToast("");
    try {
      await fn();
      await loadAll();
      if (selectedJobId !== null) {
        const detail = await api.getJobDetail(selectedJobId);
        setJobDetail(detail);
      }
      setToast(label);
    } catch (err: any) {
      setToast(`Error: ${err.message || err}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div>
            <h1 className="text-lg font-bold tracking-tight text-white">Hermes Agentic Job Ops</h1>
            <p className="text-xs text-slate-400">
              Cross-CLI Pipeline Console • Worker + Frontier Advisor • Least-Privilege Enforced
            </p>
          </div>
          {toast && (
            <div className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200">
              {toast}
            </div>
          )}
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
      </header>

      <main className="mx-auto max-w-7xl p-6">
        {activeTab === 0 && (
          <DashboardTab
            dashboard={dashboard}
            busy={busy}
            onRefresh={() => runAction(async () => {}, "Dashboard refreshed.")}
            onRunQuickSample={() =>
              runAction(async () => {
                const res = await api.discover({ portal: "direct_ats" });
                setSelectedJobId(res.job_id);
              }, "Phase A Discovery completed.")
            }
            onRunFullSample={() =>
              runAction(async () => {
                const res = await api.runFull({ portal: "direct_ats" });
                setSelectedJobId(res.discover.job_id);
              }, "Full pipeline completed.")
            }
            onNavigateTab={(tab, jid) => {
              if (jid !== undefined) setSelectedJobId(jid);
              setActiveTab(tab);
            }}
          />
        )}

        {activeTab === 1 && (
          <DiscoveryTab
            jobs={jobs}
            portals={config?.portals || {}}
            busy={busy}
            onDiscover={(payload) =>
              runAction(async () => {
                const res = await api.discover(payload);
                setSelectedJobId(res.job_id);
              }, "Phase A Discovery completed.")
            }
            onDecision={(id, action) =>
              runAction(async () => {
                await api.decision(id, action);
              }, `Job #${id} marked ${action}.`)
            }
            onSelectJob={(id, tab) => {
              setSelectedJobId(id);
              setActiveTab(tab);
            }}
          />
        )}

        {activeTab === 2 && (
          <CvStudioTab
            jobs={jobs}
            selectedJobId={selectedJobId}
            jobDetail={jobDetail}
            archetypes={config?.candidate?.archetypes || []}
            onSelectJobId={setSelectedJobId}
            busy={busy}
            onGenerate={(id, arch) =>
              runAction(async () => {
                await api.generate(id, arch);
              }, `Generated staged .docx artifacts for job #${id}.`)
            }
          />
        )}

        {activeTab === 3 && (
          <RedTeamTab
            jobs={jobs}
            selectedJobId={selectedJobId}
            jobDetail={jobDetail}
            onSelectJobId={setSelectedJobId}
            busy={busy}
            onReview={(id) =>
              runAction(async () => {
                await api.review(id, true);
              }, `Recruiter Red-Team Gate completed for job #${id}.`)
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
              runAction(async () => {
                await api.sync(id);
              }, `Synced job #${id} to Google Drive & Tracker.`)
            }
            onPrefill={(id) =>
              runAction(async () => {
                const res = await api.prefill(id);
                setPrefillResult(res);
              }, `Prefill ready for job #${id} (paused before Submit).`)
            }
            onMarkApplied={(id) =>
              runAction(async () => {
                await api.decision(id, "mark_applied");
              }, `Job #${id} marked Applied.`)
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
            onSaveCredentials={(portal, email, password) =>
              runAction(async () => {
                await api.saveCredentials(portal, email, password);
              }, `Saved local credentials for ${portal} (chmod 600).`)
            }
            onDeleteCredentials={(portal) =>
              runAction(async () => {
                await api.deleteCredentials(portal);
              }, `Cleared local credentials for ${portal}.`)
            }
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
          />
        )}
      </main>
    </div>
  );
}
