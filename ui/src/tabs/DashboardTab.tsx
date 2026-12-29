import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Cpu,
  Download,
  Play,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { api } from "../api";

interface Props {
  dashboard: any;
  onRefresh: () => void;
  onPullFromDrive: () => void;
  onRunQuickSample: () => void;
  onRunFullSample: () => void;
  busy: boolean;
  onNavigateTab: (tab: number, jobId?: number) => void;
  onOpenDiscoveryPreset?: (preset: {
    bucket?: "open" | "applied" | "discarded";
    appliedDateFilter?: string;
    sortBy?: "priority" | "latest_discovered" | "earliest_expiry" | "highest_fit" | "latest_applied" | "oldest_applied";
  }) => void;
}

export const DashboardTab: React.FC<Props> = ({
  dashboard,
  onRefresh,
  onPullFromDrive,
  onRunQuickSample,
  onRunFullSample,
  busy,
  onNavigateTab,
  onOpenDiscoveryPreset,
}) => {
  const today = dashboard?.today || {};
  const funnel = dashboard?.funnel || {};
  const telemetry = dashboard?.telemetry || {};
  const providers = dashboard?.providers || {};
  const setup = dashboard?.setup_checklist || {};
  const budget = dashboard?.budget || {};
  const cum = telemetry.cumulative || {};
  const todayTok = telemetry.today || {};

  const [stepFilter, setStepFilter] = useState("");
  const [eventFilter, setEventFilter] = useState("");
  const [filteredEvents, setFilteredEvents] = useState<any[]>([]);
  const [expandedChannels, setExpandedChannels] = useState<Record<string, boolean>>({});

  const toggleChannel = (channel: string) =>
    setExpandedChannels((prev) => ({ ...prev, [channel]: !prev[channel] }));

  const loadFilteredLogs = useCallback(async () => {
    try {
      const res = await api.getTelemetry({
        step: stepFilter || undefined,
        event: eventFilter || undefined,
        limit: 12,
      });
      setFilteredEvents(res.events || []);
    } catch {
      setFilteredEvents([]);
    }
  }, [stepFilter, eventFilter]);

  useEffect(() => {
    if (dashboard) {
      loadFilteredLogs();
    }
  }, [dashboard, loadFilteredLogs]);

  if (!dashboard) {
    return <div className="p-8 text-slate-400">Loading pipeline telemetry...</div>;
  }

  return (
    <div className="space-y-6">
      {/* Agentic Setup Readiness Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-semibold text-white">System Setup:</span>
          <span className={`rounded px-2 py-0.5 ${setup.providers_ready ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>
            Providers: {setup.providers_ready ? "READY" : "MOCK ONLY"}
          </span>
          <span className={`rounded px-2 py-0.5 ${setup.master_cv_ready ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>
            Master CV: {setup.master_cv_ready ? "READY" : "MISSING"}
          </span>
          <span className={`rounded px-2 py-0.5 ${setup.ego_lite_ready ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>
            ego-lite: {setup.ego_lite_ready ? "READY" : "NOT INSTALLED"}
          </span>
          <span className={`rounded px-2 py-0.5 ${(setup.missing_auth_portals || []).length === 0 ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"}`}>
            Portal Creds: {setup.credentials_set_count ?? 0} SET
            {(setup.missing_auth_portals || []).length > 0 ? ` (Missing: ${(setup.missing_auth_portals || []).join(", ")})` : ""}
          </span>
          <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
            Portals: {setup.portals_count ?? 0}
          </span>
        </div>
        <button
          onClick={() => onNavigateTab(5)}
          className="rounded-lg border border-indigo-500/40 bg-indigo-950/60 px-3 py-1.5 font-medium text-indigo-300 hover:bg-indigo-900/60"
        >
          Configure Credentials & Portals →
        </button>
      </div>

      {/* Quick-Run Controls */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div>
          <h2 className="text-lg font-semibold text-white">Today & Pipeline Control</h2>
          <p className="text-xs text-slate-400">
            Local Mode: {dashboard.dry_run ? "DRY-RUN (Deterministic Mock)" : "LIVE PROVIDERS"} • Date: {today.date}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={onRefresh}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
          <button
            onClick={onPullFromDrive}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-700/70 bg-sky-950/70 px-3 py-2 text-xs font-medium text-sky-200 hover:bg-sky-900/70 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" /> Pull Google Drive Data
          </button>
          <button
            onClick={onRunQuickSample}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" /> Run Phase A Discovery
          </button>
          {dashboard.dry_run && (
            <button
              onClick={onRunFullSample}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" /> Run Demo (Dry Run)
            </button>
          )}
        </div>
      </div>

      {/* Today's & Cumulative Snapshot */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {[
          {
            label: "Total Jobs Identified",
            val: today.total_identified ?? funnel.total_surfaced ?? 0,
            sub: "Total roles in pipeline",
          },
          {
            label: "Jobs Identified Today",
            val: today.identified_today ?? today.discovered_today ?? 0,
            sub: "Logged or discovered today",
          },
          { label: "Pending Human Approval", val: today.pending_approvals ?? 0, sub: "Awaiting Phase B gate" },
          {
            label: "Applied Today / Follow-Ups",
            val: `${today.applied_today ?? 0} / ${today.follow_ups_due_count ?? 0}`,
            sub: "Applied today / 7d+ follow-up due",
          },
          { label: "Synced Today", val: today.synced_today ?? 0, sub: "Drive + Tracker updated" },
        ].map((card) => (
          <div key={card.label} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="text-xs font-medium uppercase tracking-wider text-slate-400">{card.label}</div>
            <div className="mt-2 text-3xl font-bold text-white">{card.val}</div>
            <div className="mt-1 text-xs text-slate-500">{card.sub}</div>
          </div>
        ))}
      </div>

      {/* Pipeline Funnel & Work Mode Split */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Activity className="h-4 w-4 text-indigo-400" /> Pipeline Funnel (QA Leadership Reports Roll-up)
            </h3>
            <span className="text-xs text-slate-400">Surfaced: {funnel.total_surfaced ?? 0}</span>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { k: "Applied", v: funnel.applied ?? 0, cls: "text-emerald-400" },
              { k: "Ready to Apply", v: funnel.ready_to_apply ?? 0, cls: "text-sky-400" },
              { k: "Decision Pending", v: funnel.decision_pending ?? 0, cls: "text-amber-400" },
              { k: "Discarded", v: funnel.discarded ?? 0, cls: "text-rose-400" },
            ].map((item) => (
              <div key={item.k} className="rounded-lg bg-slate-950/70 p-3">
                <div className="text-xs text-slate-400">{item.k}</div>
                <div className={`mt-1 text-2xl font-bold ${item.cls}`}>{item.v}</div>
              </div>
            ))}
          </div>

          <div className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <div className="mb-2 text-xs font-semibold uppercase text-slate-400">Work Mode Split</div>
              <div className="space-y-1.5 text-xs">
                {Object.entries(funnel.work_mode_split || {}).map(([mode, count]) => (
                  <div key={mode} className="flex items-center justify-between rounded bg-slate-950/60 px-2.5 py-1.5">
                    <span className="text-slate-300">{mode}</span>
                    <span className="font-mono font-semibold text-white">{String(count)}</span>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <div className="mb-2 flex items-center justify-between">
                <span className="text-xs font-semibold uppercase text-slate-400">Channel Yield</span>
                <span className="text-[11px] text-slate-500">Click channel for breakdown</span>
              </div>
              <div className="space-y-1.5 text-xs">
                {(funnel.channel_hierarchy || []).length === 0 ? (
                  Object.entries(funnel.channel_yield || {}).length === 0 ? (
                    <div className="text-slate-500">No channels recorded yet.</div>
                  ) : (
                    Object.entries(funnel.channel_yield || {}).map(([ch, count]) => (
                      <div key={ch} className="flex items-center justify-between rounded bg-slate-950/60 px-2.5 py-1.5">
                        <span className="text-slate-300">{ch}</span>
                        <span className="font-mono font-semibold text-white">{String(count)}</span>
                      </div>
                    ))
                  )
                ) : (
                  (funnel.channel_hierarchy || []).map((cat: any) => {
                    const isOpen = Boolean(expandedChannels[cat.channel]);
                    const subs: any[] = cat.subchannels || [];
                    return (
                      <div key={cat.channel} className="rounded bg-slate-950/60">
                        <button
                          type="button"
                          onClick={() => toggleChannel(cat.channel)}
                          className="flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left hover:bg-slate-900/80"
                        >
                          <span className="inline-flex items-center gap-1.5 font-medium text-slate-200">
                            {isOpen ? (
                              <ChevronDown className="h-3.5 w-3.5 text-indigo-400" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5 text-slate-500" />
                            )}
                            {cat.channel}
                          </span>
                          <span className="font-mono font-semibold text-white">{cat.total}</span>
                        </button>
                        {isOpen && (
                          <div className="border-t border-slate-800/80 px-3 py-2 space-y-1.5">
                            <div className="flex flex-wrap gap-1.5 text-[10px]">
                              <span className="rounded bg-emerald-950/80 px-1.5 py-0.5 text-emerald-300">
                                Applied: {cat.applied}
                              </span>
                              <span className="rounded bg-sky-950/80 px-1.5 py-0.5 text-sky-300">
                                Ready: {cat.ready_to_apply}
                              </span>
                              <span className="rounded bg-amber-950/80 px-1.5 py-0.5 text-amber-300">
                                Pending: {cat.decision_pending}
                              </span>
                              <span className="rounded bg-rose-950/80 px-1.5 py-0.5 text-rose-300">
                                Discarded: {cat.discarded}
                              </span>
                            </div>
                            <div className="space-y-1 border-l border-slate-700 pl-2.5">
                              {subs.map((sub: any) => (
                                <div
                                  key={sub.name}
                                  className="flex items-center justify-between text-[11px] text-slate-300"
                                >
                                  <span className="truncate pr-2" title={sub.name}>
                                    {sub.name}
                                  </span>
                                  <span className="shrink-0 font-mono text-slate-200">
                                    {sub.total}
                                    <span className="ml-1.5 text-[10px] text-slate-500">
                                      ({sub.applied} app)
                                    </span>
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Ready-to-Apply Direct Links */}
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" /> Ready-to-Apply Queue
          </h3>
          <div className="space-y-2">
            {(today.ready_to_apply_links || []).length === 0 ? (
              <p className="text-xs text-slate-500">No jobs have passed the Recruiter Gate yet.</p>
            ) : (
              (today.ready_to_apply_links || []).map((item: any) => (
                <div key={item.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs">
                  <div className="flex items-center justify-between font-semibold text-white">
                    <span>{item.company}</span>
                    <span className="text-emerald-400">{item.fit_score}/10</span>
                  </div>
                  <div className="text-slate-400">{item.title}</div>
                  <div className="mt-2 flex flex-wrap items-center gap-3">
                    <button
                      onClick={() => onNavigateTab(4, item.id)}
                      className="inline-flex items-center gap-1 text-indigo-400 hover:underline"
                    >
                      Open Sync & Prefill <ArrowUpRight className="h-3 w-3" />
                    </button>
                    {item.url && /^https?:\/\//i.test(String(item.url).trim()) && (
                      <a
                        href={String(item.url).trim()}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-sky-400 hover:underline"
                      >
                        Open Portal <ArrowUpRight className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Applied Activity by Date & Follow-Up Queue (7d+) */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">Applications Submitted by Date</h3>
            <button
              type="button"
              onClick={() =>
                onOpenDiscoveryPreset
                  ? onOpenDiscoveryPreset({ bucket: "applied", appliedDateFilter: "", sortBy: "latest_applied" })
                  : onNavigateTab(1)
              }
              className="text-xs text-indigo-400 hover:underline"
            >
              Open Applied Tab →
            </button>
          </div>
          {(today.applied_by_date || []).length === 0 ? (
            <p className="text-xs text-slate-500">No dated applications recorded yet.</p>
          ) : (
            <div className="flex flex-wrap gap-2 text-xs">
              {(today.applied_by_date || []).map((row: any) => (
                <button
                  key={row.date}
                  type="button"
                  onClick={() =>
                    onOpenDiscoveryPreset
                      ? onOpenDiscoveryPreset({
                          bucket: "applied",
                          appliedDateFilter: row.date,
                          sortBy: "latest_applied",
                        })
                      : onNavigateTab(1)
                  }
                  title={`Filter Applied jobs submitted on ${row.date}`}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-1.5 hover:border-indigo-500/50 hover:bg-slate-900"
                >
                  <span className="font-mono text-slate-300">{row.date}</span>
                  <span className="rounded-full bg-emerald-950 px-2 py-0.5 font-semibold text-emerald-300">
                    {row.count}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white">Follow-Up Due (Applied ≥ 7 Days Ago)</h3>
            <div className="flex items-center gap-2">
              <span className="rounded bg-amber-950 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                {today.follow_ups_due_count ?? 0} due
              </span>
              {(today.follow_ups_due_count ?? 0) > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    onOpenDiscoveryPreset
                      ? onOpenDiscoveryPreset({
                          bucket: "applied",
                          appliedDateFilter: "followup_7d",
                          sortBy: "oldest_applied",
                        })
                      : onNavigateTab(1)
                  }
                  className="text-xs font-medium text-indigo-400 hover:underline"
                >
                  Open All Due in Discovery →
                </button>
              )}
            </div>
          </div>
          {(today.follow_up_queue || []).length === 0 ? (
            <p className="text-xs text-slate-500">No applications have crossed 7 days yet.</p>
          ) : (
            <div className="max-h-72 space-y-2 overflow-auto">
              {(today.follow_up_queue || []).map((item: any) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-semibold text-white">
                      {item.company} — <span className="font-normal text-slate-300">{item.title}</span>
                    </div>
                    <div className="text-[11px] text-slate-400">
                      Applied: <span className="font-mono text-slate-200">{item.applied_date}</span> ({item.days_since_applied}d ago)
                    </div>
                  </div>
                  {item.url && /^https?:\/\//i.test(String(item.url).trim()) && (
                    <a
                      href={String(item.url).trim()}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex shrink-0 items-center gap-1 text-sky-400 hover:underline"
                    >
                      Portal <ArrowUpRight className="h-3 w-3" />
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Provider Health & Token Telemetry */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
            <Cpu className="h-4 w-4 text-sky-400" /> Provider Health (Keys Never Exposed)
          </h3>
          <div className="space-y-2 text-xs">
            {Object.entries(providers).map(([name, info]: [string, any]) => (
              <div key={name} className="flex items-center justify-between rounded-lg bg-slate-950/60 px-3 py-2">
                <div>
                  <span className="font-semibold text-white">{name}</span>
                  <span className="ml-2 text-slate-400">{info.label}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                    {info.key_status}
                  </span>
                  <span
                    className={`rounded px-2 py-0.5 font-semibold ${
                      info.ready ? "bg-emerald-950 text-emerald-300" : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {info.ready ? "READY" : "STANDBY"}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">Budget, Spend & Token Burn</h3>
            <span
              className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                budget.hard_cap_reached
                  ? "bg-rose-950 text-rose-300"
                  : budget.soft_downgrade_active
                    ? "bg-amber-950 text-amber-300"
                    : "bg-emerald-950 text-emerald-300"
              }`}
            >
              {budget.hard_cap_reached
                ? "HARD CAP REACHED"
                : budget.soft_downgrade_active
                  ? "SOFT DOWNGRADE ACTIVE"
                  : budget.enabled
                    ? "WITHIN BUDGET"
                    : "BUDGET OFF"}
            </span>
          </div>

          {/* Daily & Monthly USD Caps */}
          <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
            <div className="rounded-lg bg-slate-950/70 p-3">
              <div className="flex justify-between text-slate-400">
                <span>Daily Spend</span>
                <span className="font-mono text-white">
                  ${Number(budget.today_usd || 0).toFixed(4)} / ${Number(budget.daily_usd_cap || 0).toFixed(2)}
                </span>
              </div>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className={`h-full ${
                    (budget.daily_pct || 0) >= 100
                      ? "bg-rose-500"
                      : (budget.daily_pct || 0) >= (budget.soft_downgrade_pct || 0.8) * 100
                        ? "bg-amber-500"
                        : "bg-emerald-500"
                  }`}
                  style={{ width: `${Math.min(100, budget.daily_pct || 0)}%` }}
                />
              </div>
            </div>
            <div className="rounded-lg bg-slate-950/70 p-3">
              <div className="flex justify-between text-slate-400">
                <span>Monthly Spend</span>
                <span className="font-mono text-white">
                  ${Number(budget.month_usd || 0).toFixed(4)} / ${Number(budget.monthly_usd_cap || 0).toFixed(2)}
                </span>
              </div>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className={`h-full ${
                    (budget.monthly_pct || 0) >= 100
                      ? "bg-rose-500"
                      : (budget.monthly_pct || 0) >= (budget.soft_downgrade_pct || 0.8) * 100
                        ? "bg-amber-500"
                        : "bg-indigo-500"
                  }`}
                  style={{ width: `${Math.min(100, budget.monthly_pct || 0)}%` }}
                />
              </div>
            </div>
          </div>

          <div className="mb-4 grid grid-cols-3 gap-3 text-xs">
            <div className="rounded-lg bg-slate-950/70 p-3">
              <div className="text-slate-400">Today Tokens</div>
              <div className="mt-1 font-mono text-base font-bold text-white">
                {(todayTok.input_tokens || 0) + (todayTok.output_tokens || 0)}
              </div>
            </div>
            <div className="rounded-lg bg-slate-950/70 p-3">
              <div className="text-slate-400">Cumulative Tokens</div>
              <div className="mt-1 font-mono text-base font-bold text-white">
                {(cum.input_tokens || 0) + (cum.output_tokens || 0)}
              </div>
            </div>
            <div className="rounded-lg bg-slate-950/70 p-3">
              <div className="text-slate-400">Fallbacks / Downgrades</div>
              <div className="mt-1 font-mono text-base font-bold text-amber-400">
                {cum.fallback_triggers || 0} / {cum.downgraded_calls || 0}
              </div>
            </div>
          </div>
          <div className="space-y-1.5 text-xs">
            {(telemetry.by_step_tier || []).map((row: any, i: number) => (
              <div key={i} className="flex items-center justify-between rounded bg-slate-950/60 px-2.5 py-1.5">
                <span className="text-slate-300">
                  {row.step} <span className="text-indigo-400">({row.tier})</span>
                </span>
                <span className="font-mono text-slate-200">
                  {row.input_tokens} in / {row.output_tokens} out • ${Number(row.cost_usd || 0).toFixed(4)}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Compact Sub-Task Logs & Telemetry Export */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="font-semibold text-white">High-Value Sub-Task Logs &amp; Telemetry Export</div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={stepFilter}
              onChange={(e) => setStepFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
            >
              <option value="">All Steps</option>
              <option value="discover">discover</option>
              <option value="generate">generate</option>
              <option value="review">review</option>
              <option value="escalate">escalate</option>
              <option value="sync">sync</option>
              <option value="prefill">prefill</option>
              <option value="auth">auth</option>
            </select>
            <select
              value={eventFilter}
              onChange={(e) => setEventFilter(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
            >
              <option value="">All Events</option>
              <option value="llm_call">llm_call</option>
              <option value="budget_event">budget_event</option>
              <option value="scrape_sanitize">scrape_sanitize</option>
              <option value="docx_lint">docx_lint</option>
              <option value="redteam_gate">redteam_gate</option>
              <option value="drive_sync">drive_sync</option>
              <option value="portal_prefill">portal_prefill</option>
              <option value="credential_test">credential_test</option>
              <option value="mcp_server_test">mcp_server_test</option>
              <option value="mcp_call">mcp_call</option>
              <option value="mcp_policy_block">mcp_policy_block</option>
              <option value="discovery_filter_block">discovery_filter_block</option>
            </select>
            <a
              href={`/api/telemetry/export?format=csv&source=telemetry${stepFilter ? `&step=${encodeURIComponent(stepFilter)}` : ""}`}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 font-medium text-slate-200 hover:bg-slate-700"
            >
              <Download className="h-3 w-3" /> Telemetry CSV
            </a>
            <a
              href={`/api/telemetry/export?format=jsonl&source=events${stepFilter ? `&step=${encodeURIComponent(stepFilter)}` : ""}${eventFilter ? `&event=${encodeURIComponent(eventFilter)}` : ""}`}
              className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2.5 py-1 font-medium text-slate-200 hover:bg-slate-700"
            >
              <Download className="h-3 w-3" /> Events JSONL
            </a>
          </div>
        </div>

        {filteredEvents.length === 0 ? (
          <div className="text-slate-500">No high-value JSONL sub-task events logged for this filter yet.</div>
        ) : (
          <div className="max-h-48 space-y-1 overflow-auto">
            {filteredEvents.map((ev, i) => (
              <div key={i} className="flex flex-wrap items-center justify-between gap-2 rounded bg-slate-950/70 px-3 py-1.5">
                <div className="truncate">
                  <span className="font-mono font-semibold text-sky-300">{ev.event}</span>
                  <span className="ml-2 text-slate-400">
                    [{ev.step}
                    {ev.job_id ? ` #${ev.job_id}` : ""}]
                  </span>
                  <span className="ml-2 font-mono text-[11px] text-slate-300">{JSON.stringify(ev.details)}</span>
                </div>
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">{ev.status}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
