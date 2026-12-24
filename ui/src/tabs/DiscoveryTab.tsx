import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CalendarClock,
  Check,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  Download,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Pause,
  Play,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { JobRecord } from "../api";
import { SegmentedToggle } from "../components/SegmentedToggle";

interface Props {
  jobs: JobRecord[];
  portals: Record<string, any>;
  atsDirectOnlyDiscovery?: boolean;
  dailySchedule?: { lookback_hours?: number; window_label?: string };
  preset?: {
    bucket?: "open" | "applied" | "discarded";
    appliedDateFilter?: string;
    sortBy?: "priority" | "latest_discovered" | "earliest_expiry" | "highest_fit" | "latest_applied" | "oldest_applied";
    key: number;
  } | null;
  onDiscover: (payload: Record<string, unknown>) => Promise<void>;
  onDiscoverBatch: (rawFindings: string, logToReports: boolean) => Promise<void>;
  onDailyScan: (logToReports: boolean, lookbackHours?: number) => Promise<void>;
  onPullFromDrive: () => Promise<void>;
  onLogReports: (jobIds?: number[]) => Promise<void>;
  onDecision: (id: number, action: "approve" | "hold" | "discard") => Promise<void>;
  onFetchJd: (id: number) => Promise<void>;
  onSelectJob: (id: number, tab: number) => void;
  onQueueBatchPhaseB?: (jobIds: number[], targetTab: number) => Promise<void>;
  busy: boolean;
}

const isSafeHttpUrl = (u?: string): boolean => Boolean(u && /^https?:\/\//i.test(u.trim()));

export const DiscoveryTab: React.FC<Props> = ({
  jobs,
  portals,
  atsDirectOnlyDiscovery = false,
  dailySchedule,
  preset,
  onDiscover,
  onDiscoverBatch,
  onDailyScan,
  onPullFromDrive,
  onLogReports,
  onDecision,
  onFetchJd,
  onSelectJob,
  onQueueBatchPhaseB,
  busy,
}) => {
  const [ingestMode, setIngestMode] = useState<"batch" | "single">("batch");
  const [batchText, setBatchText] = useState("");
  const [batchLogReports, setBatchLogReports] = useState(true);
  const [scanLogReports, setScanLogReports] = useState(true);
  const [company, setCompany] = useState("");
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("Remote");
  const [url, setUrl] = useState("");
  const [jdText, setJdText] = useState("");
  const [expandedJobs, setExpandedJobs] = useState<Record<number, boolean>>({});
  const [bucketTab, setBucketTab] = useState<"open" | "applied" | "discarded">("open");
  const [statusFilter, setStatusFilter] = useState("");
  const [portalFilter, setPortalFilter] = useState("");
  const [companyFilter, setCompanyFilter] = useState("");
  const [locationFilter, setLocationFilter] = useState("");
  const [expiryFilter, setExpiryFilter] = useState("");
  const [minFitFilter, setMinFitFilter] = useState("");
  const [discoveredWindowFilter, setDiscoveredWindowFilter] = useState("");
  const [appliedDateFilter, setAppliedDateFilter] = useState("");
  const [directUrlOnly, setDirectUrlOnly] = useState(false);
  const [atsOnly, setAtsOnly] = useState(false);
  const [sortBy, setSortBy] = useState<
    "priority" | "latest_discovered" | "earliest_expiry" | "highest_fit" | "latest_applied" | "oldest_applied"
  >("priority");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedBatchIds, setSelectedBatchIds] = useState<number[]>([]);

  const toggleBatchId = (id: number) => {
    setSelectedBatchIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length < 10 ? [...prev, id] : prev
    );
  };

  useEffect(() => {
    if (!preset) return;
    if (preset.bucket) {
      setBucketTab(preset.bucket);
      if (preset.bucket !== "open") setStatusFilter("");
    }
    if (preset.appliedDateFilter !== undefined) {
      setAppliedDateFilter(preset.appliedDateFilter);
    }
    if (preset.sortBy) {
      setSortBy(preset.sortBy);
    }
  }, [preset]);

  const appliedDateOptions = useMemo(() => {
    const s = new Set<string>();
    jobs.forEach((j) => {
      if (j.status === "applied" && j.applied_date) s.add(j.applied_date);
    });
    return Array.from(s).sort((a, b) => b.localeCompare(a));
  }, [jobs]);

  const bucketCounts = useMemo(() => {
    let open = 0;
    let applied = 0;
    let discarded = 0;
    for (const j of jobs) {
      if (j.status === "applied") applied += 1;
      else if (j.status === "discarded") discarded += 1;
      else open += 1;
    }
    return { open, applied, discarded };
  }, [jobs]);

  const bucketJobs = useMemo(() => {
    return jobs.filter((j) => {
      if (bucketTab === "applied") return j.status === "applied";
      if (bucketTab === "discarded") return j.status === "discarded";
      return j.status !== "applied" && j.status !== "discarded";
    });
  }, [jobs, bucketTab]);

  const toggleExpanded = (id: number) =>
    setExpandedJobs((prev) => ({ ...prev, [id]: !prev[id] }));

  const portalOptions = useMemo(() => {
    const s = new Set<string>();
    jobs.forEach((j) => s.add(j.channel_category || j.portal || "Other / Manual"));
    return Array.from(s).sort((a, b) => a.localeCompare(b));
  }, [jobs]);

  const companyOptions = useMemo(() => {
    const s = new Set<string>();
    jobs.forEach((j) => {
      if (j.company) s.add(j.company);
    });
    return Array.from(s).sort((a, b) => a.localeCompare(b));
  }, [jobs]);

  const locationPresetOptions = useMemo(() => {
    const base = new Set(["Remote", "Gurugram", "Noida", "Delhi", "Hybrid", "Onsite"]);
    jobs.forEach((j) => {
      if (j.work_mode && j.work_mode !== "Unknown") base.add(j.work_mode);
    });
    return Array.from(base);
  }, [jobs]);

  const filteredJobs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const compQ = companyFilter.trim().toLowerCase();
    const locQ = locationFilter.trim().toLowerCase();
    const minFit = minFitFilter ? Number(minFitFilter) : null;
    const todayStr = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
    const todayMs = new Date(`${todayStr}T00:00:00Z`).getTime();

    const list = bucketJobs.filter((j) => {
      if (bucketTab === "open" && statusFilter) {
        if (statusFilter === "ready_to_apply") {
          if (!["ready_to_sync", "synced", "prefilled_awaiting_submit"].includes(j.status)) return false;
        } else if (j.status !== statusFilter) {
          return false;
        }
      }
      if (directUrlOnly && !isSafeHttpUrl(j.url)) return false;
      if (atsOnly && !j.ats_collision_flag) return false;
      if (portalFilter && (j.channel_category || j.portal || "Other / Manual") !== portalFilter) return false;
      if (compQ && !j.company.toLowerCase().includes(compQ)) return false;
      if (locQ && !`${j.location} ${j.work_mode}`.toLowerCase().includes(locQ)) return false;
      if (minFit !== null && j.fit_score < minFit) return false;

      const dte = typeof j.days_to_expiry === "number" ? j.days_to_expiry : null;
      if (expiryFilter === "expiring_soon" && (dte === null || dte < 0)) return false;
      if (expiryFilter === "today" && dte !== 0) return false;
      if (expiryFilter === "within_3d" && (dte === null || dte < 0 || dte > 3)) return false;
      if (expiryFilter === "within_7d" && (dte === null || dte < 0 || dte > 7)) return false;
      if (expiryFilter === "has_deadline" && !j.expiry_date) return false;
      if (expiryFilter === "expired" && (dte === null || dte >= 0)) return false;

      if (discoveredWindowFilter) {
        const dStr = (j.discovery_date || j.created_at || "").slice(0, 10);
        if (!dStr) return false;
        const dMs = new Date(`${dStr}T00:00:00Z`).getTime();
        const ageDays = Math.floor((todayMs - dMs) / 86400000);
        if (discoveredWindowFilter === "today" && ageDays !== 0) return false;
        if (discoveredWindowFilter === "3d" && (ageDays < 0 || ageDays > 3)) return false;
        if (discoveredWindowFilter === "7d" && (ageDays < 0 || ageDays > 7)) return false;
      }

      if (bucketTab === "applied" && appliedDateFilter) {
        const aStr = (j.applied_date || "").slice(0, 10);
        if (!aStr) return false;
        if (/^\d{4}-\d{2}-\d{2}$/.test(appliedDateFilter)) {
          if (aStr !== appliedDateFilter) return false;
        } else {
          const aMs = new Date(`${aStr}T00:00:00Z`).getTime();
          const ageDays = Math.floor((todayMs - aMs) / 86400000);
          if (appliedDateFilter === "today" && ageDays !== 0) return false;
          if (appliedDateFilter === "3d" && (ageDays < 0 || ageDays > 3)) return false;
          if (appliedDateFilter === "7d" && (ageDays < 0 || ageDays > 7)) return false;
          if (appliedDateFilter === "followup_7d" && ageDays < 7) return false;
        }
      }

      if (!q) return true;
      const hay = `${j.title} ${j.company} ${j.location} ${j.portal} ${j.channel_category || ""} ${j.jd_text}`.toLowerCase();
      return hay.includes(q);
    });

    const priorityCompare = (a: JobRecord, b: JobRecord) => {
      const aExp = typeof a.days_to_expiry === "number" ? a.days_to_expiry : null;
      const bExp = typeof b.days_to_expiry === "number" ? b.days_to_expiry : null;
      const aGrp = aExp !== null && aExp >= 0 ? 0 : aExp === null ? 1 : 2;
      const bGrp = bExp !== null && bExp >= 0 ? 0 : bExp === null ? 1 : 2;
      if (aGrp !== bGrp) return aGrp - bGrp;
      if (aGrp === 0 && aExp !== null && bExp !== null && aExp !== bExp) return aExp - bExp;
      if (aGrp === 2 && aExp !== null && bExp !== null && aExp !== bExp) return bExp - aExp;
      const aDisc = a.discovery_date || "";
      const bDisc = b.discovery_date || "";
      if (aDisc !== bDisc) return bDisc.localeCompare(aDisc);
      if (a.fit_score !== b.fit_score) return b.fit_score - a.fit_score;
      return b.id - a.id;
    };

    return [...list].sort((a, b) => {
      if (sortBy === "latest_applied") {
        const aCmp = (b.applied_date || "").localeCompare(a.applied_date || "");
        if (aCmp !== 0) return aCmp;
        return b.fit_score - a.fit_score || b.id - a.id;
      }
      if (sortBy === "oldest_applied") {
        const aCmp = (a.applied_date || "9999-99-99").localeCompare(b.applied_date || "9999-99-99");
        if (aCmp !== 0) return aCmp;
        return b.fit_score - a.fit_score || a.id - b.id;
      }
      if (sortBy === "latest_discovered") {
        const dCmp = (b.discovery_date || "").localeCompare(a.discovery_date || "");
        if (dCmp !== 0) return dCmp;
        return b.fit_score - a.fit_score || b.id - a.id;
      }
      if (sortBy === "earliest_expiry") {
        const aE = a.expiry_date || "9999-99-99";
        const bE = b.expiry_date || "9999-99-99";
        if (aE !== bE) return aE.localeCompare(bE);
        return priorityCompare(a, b);
      }
      if (sortBy === "highest_fit") {
        if (b.fit_score !== a.fit_score) return b.fit_score - a.fit_score;
        return priorityCompare(a, b);
      }
      return priorityCompare(a, b);
    });
  }, [
    bucketJobs,
    bucketTab,
    statusFilter,
    portalFilter,
    companyFilter,
    locationFilter,
    expiryFilter,
    minFitFilter,
    discoveredWindowFilter,
    appliedDateFilter,
    directUrlOnly,
    atsOnly,
    sortBy,
    searchQuery,
  ]);

  const hasAnyFilter = Boolean(
    (bucketTab === "open" && statusFilter) ||
      (bucketTab === "applied" && appliedDateFilter) ||
      portalFilter ||
      companyFilter ||
      locationFilter ||
      expiryFilter ||
      minFitFilter ||
      discoveredWindowFilter ||
      directUrlOnly ||
      atsOnly ||
      searchQuery
  );

  const clearFilters = () => {
    setStatusFilter("");
    setAppliedDateFilter("");
    setPortalFilter("");
    setCompanyFilter("");
    setLocationFilter("");
    setExpiryFilter("");
    setMinFitFilter("");
    setDiscoveredWindowFilter("");
    setDirectUrlOnly(false);
    setAtsOnly(false);
    setSearchQuery("");
  };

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

  const handleBatchSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!batchText.trim()) return;
    await onDiscoverBatch(batchText, batchLogReports);
    setBatchText("");
  };

  return (
    <div className="space-y-6">
      {/* Phase A Sync & Daily Multi-Portal Scan Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4 text-xs">
        <div className="space-y-1">
          <div className="flex items-center gap-2 font-semibold text-white">
            <CalendarClock className="h-4 w-4 text-indigo-400" />
            Phase A Operations — Gemini Bridge &amp; Unified Daily Scan
          </div>
          <div className="text-slate-400">
            Active Lookback Window:{" "}
            <span className="rounded bg-indigo-950 px-2 py-0.5 font-mono text-indigo-300">
              {dailySchedule?.window_label || "Auto (72h Mon / 48h Tue–Fri)"}
            </span>
          </div>
          <div className="text-slate-400">
            Discovery Mode:{" "}
            <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-slate-200">
              {atsDirectOnlyDiscovery ? "ATS/Direct Only" : "All Portals"}
            </span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={scanLogReports}
              onChange={(e) => setScanLogReports(e.target.checked)}
            />
            <span>Auto-log to QA Reports</span>
          </label>
          <button
            type="button"
            disabled={busy}
            onClick={() => onDailyScan(scanLogReports, dailySchedule?.lookback_hours)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" /> Run Daily Scan ({dailySchedule?.lookback_hours || 48}h)
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onPullFromDrive()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-700/70 bg-sky-950/70 px-3 py-2 font-medium text-sky-200 hover:bg-sky-900/70 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" /> Pull Latest Sheets
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => onLogReports()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" /> Log Surfaced to QA Reports
          </button>
        </div>
      </div>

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

      {/* Batch Gemini Findings / Single JD Toggle */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            {ingestMode === "batch" ? (
              <>
                <ClipboardList className="h-4 w-4 text-emerald-400" /> Paste 9:30 AM Gemini Findings / Batch URLs
              </>
            ) : (
              <>
                <Search className="h-4 w-4 text-indigo-400" /> Ingest Single JD / Direct Portal URL
              </>
            )}
          </h3>
          <SegmentedToggle
            options={[
              { value: "batch", label: "Batch Gemini Paste" },
              { value: "single", label: "Single JD / URL" },
            ]}
            value={ingestMode}
            onChange={setIngestMode}
          />
        </div>

        {ingestMode === "batch" ? (
          <form onSubmit={handleBatchSubmit} className="space-y-3 text-xs">
            <p className="text-slate-400">
              Paste the table, bulleted list, or URLs straight from your 9:30 AM Gemini chat. Each role is parsed with
              the Flash model, deduplicated against SQLite &amp; Tracker, fit-scored using your Master Prompt rules, and
              optionally logged to today&apos;s tab in <code>QA Leadership Job Reports - 2026</code>.
            </p>
            <textarea
              rows={5}
              value={batchText}
              onChange={(e) => setBatchText(e.target.value)}
              placeholder="| Company | Role | Location | Portal | URL | Summary |&#10;or bulleted list:&#10;- Test Architect at Acme Cloud | Remote | https://..."
              className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-xs text-white"
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={batchLogReports}
                  onChange={(e) => setBatchLogReports(e.target.checked)}
                />
                <span>Also log newly surfaced roles to QA Leadership Reports (replaces manual Gemini sheet prompt)</span>
              </label>
              <button
                type="submit"
                disabled={busy || !batchText.trim()}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                Import &amp; Score Batch Findings
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-3">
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
              Run Phase A Discovery &amp; Fitment
            </button>
          </form>
        )}
      </div>

      {/* Fitment Scorecards + Filter Bar */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-2">
          {(
            [
              { id: "open", label: "Open / Rest", count: bucketCounts.open },
              { id: "applied", label: "Applied", count: bucketCounts.applied },
              { id: "discarded", label: "Discarded", count: bucketCounts.discarded },
            ] as const
          ).map((sub) => {
            const active = bucketTab === sub.id;
            return (
              <button
                key={sub.id}
                type="button"
                onClick={() => {
                  setBucketTab(sub.id);
                  if (sub.id !== "open") setStatusFilter("");
                  if (sub.id === "applied") {
                    setSortBy("latest_applied");
                  } else {
                    setAppliedDateFilter("");
                    if (sortBy === "latest_applied" || sortBy === "oldest_applied") {
                      setSortBy("priority");
                    }
                  }
                }}
                className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "border-indigo-500/60 bg-indigo-600/20 text-indigo-200"
                    : "border-slate-800 bg-slate-900/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                }`}
              >
                <span>{sub.label}</span>
                <span
                  className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                    active ? "bg-indigo-500/30 text-indigo-100" : "bg-slate-800 text-slate-300"
                  }`}
                >
                  {sub.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-semibold text-white">
              Discovered Jobs &amp; Fitment Review{" "}
              <span className="ml-1 font-normal text-slate-400">
                (Showing {filteredJobs.length} of {bucketJobs.length} in{" "}
                {bucketTab === "open" ? "Open / Rest" : bucketTab === "applied" ? "Applied" : "Discarded"} — {jobs.length} total;
                click any job title to inspect JD &amp; portal link)
              </span>
            </div>
            {hasAnyFilter && (
              <button
                type="button"
                onClick={clearFilters}
                className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
              >
                Clear All Filters
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search title, company, stack, JD..."
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
            <select
              value={portalFilter}
              onChange={(e) => setPortalFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            >
              <option value="">All Portals / Channels</option>
              {portalOptions.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
            <div>
              <input
                type="text"
                list="discovery-company-list"
                value={companyFilter}
                onChange={(e) => setCompanyFilter(e.target.value)}
                placeholder="Filter company..."
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
              />
              <datalist id="discovery-company-list">
                {companyOptions.map((c) => (
                  <option key={c} value={c} />
                ))}
              </datalist>
            </div>
            <div>
              <input
                type="text"
                list="discovery-location-list"
                value={locationFilter}
                onChange={(e) => setLocationFilter(e.target.value)}
                placeholder="Filter location / work mode..."
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
              />
              <datalist id="discovery-location-list">
                {locationPresetOptions.map((l) => (
                  <option key={l} value={l} />
                ))}
              </datalist>
            </div>
          </div>

          <div className={`grid grid-cols-1 gap-2 sm:grid-cols-2 ${bucketTab === "open" || bucketTab === "applied" ? "lg:grid-cols-5" : "lg:grid-cols-4"}`}>
            <select
              value={expiryFilter}
              onChange={(e) => setExpiryFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            >
              <option value="">All Expiry / Deadlines</option>
              <option value="expiring_soon">Expiring Soon (Upcoming)</option>
              <option value="today">Closing Today (≤ 24h)</option>
              <option value="within_3d">Closing Within 3 Days</option>
              <option value="within_7d">Closing Within 7 Days</option>
              <option value="has_deadline">Has Explicit Closing Date</option>
              <option value="expired">Already Expired</option>
            </select>
            {bucketTab === "open" && (
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
              >
                <option value="">All Open Statuses</option>
                <option value="discovered">Pending Approval (discovered)</option>
                <option value="approved">Approved</option>
                <option value="review_failed">Needs Revision (review_failed)</option>
                <option value="ready_to_apply">Ready to Apply (ready/synced/prefill)</option>
                <option value="hold">Hold / Decision Pending</option>
              </select>
            )}
            {bucketTab === "applied" && (
              <select
                value={appliedDateFilter}
                onChange={(e) => setAppliedDateFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
              >
                <option value="">All Applied Dates</option>
                <option value="today">Applied Today</option>
                <option value="3d">Applied Last 3 Days</option>
                <option value="7d">Applied Last 7 Days</option>
                <option value="followup_7d">Applied 7+ Days Ago (Follow-Up Due)</option>
                {appliedDateOptions.map((d) => (
                  <option key={d} value={d}>
                    Applied on {d}
                  </option>
                ))}
              </select>
            )}
            <select
              value={minFitFilter}
              onChange={(e) => setMinFitFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            >
              <option value="">Any Fit Score</option>
              <option value="8.5">Fit ≥ 8.5 (Top Priority)</option>
              <option value="7.5">Fit ≥ 7.5 (Strong)</option>
              <option value="7.0">Fit ≥ 7.0 (Good)</option>
              <option value="6.0">Fit ≥ 6.0 (Borderline+)</option>
            </select>
            <select
              value={discoveredWindowFilter}
              onChange={(e) => setDiscoveredWindowFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            >
              <option value="">All Discovery Dates</option>
              <option value="today">Discovered Today</option>
              <option value="3d">Last 3 Days</option>
              <option value="7d">Last 7 Days</option>
            </select>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            >
              {bucketTab === "applied" && (
                <>
                  <option value="latest_applied">Sort: Latest Applied First</option>
                  <option value="oldest_applied">Sort: Oldest Applied First (Follow-Up)</option>
                </>
              )}
              <option value="priority">Sort: Expiring Soon → Latest Discovered</option>
              <option value="latest_discovered">Sort: Latest Discovered First</option>
              <option value="earliest_expiry">Sort: Earliest Closing Date</option>
              <option value="highest_fit">Sort: Highest Fit Score</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-1 text-[11px] text-slate-300">
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={directUrlOnly}
                onChange={(e) => setDirectUrlOnly(e.target.checked)}
              />
              <span>Direct Portal URL Only</span>
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={atsOnly}
                onChange={(e) => setAtsOnly(e.target.checked)}
              />
              <span>ATS Multi-Req Collision Flagged</span>
            </label>
          </div>
        </div>

        {filteredJobs.length === 0 && (
          <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-6 text-center text-xs text-slate-400">
            No jobs match the current filters in{" "}
            <span className="font-semibold text-slate-200">
              {bucketTab === "open" ? "Open / Rest" : bucketTab === "applied" ? "Applied" : "Discarded"}
            </span>
            .
          </div>
        )}

        {bucketTab === "open" && onQueueBatchPhaseB && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-800/50 bg-indigo-950/25 px-4 py-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded bg-indigo-600/30 px-2 py-0.5 font-semibold text-indigo-200">
                {selectedBatchIds.length} selected (max 10)
              </span>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  setSelectedBatchIds(
                    filteredJobs
                      .filter((j) => ["approved", "drafted", "review_failed", "ready_to_sync"].includes(j.status))
                      .slice(0, 10)
                      .map((j) => j.id)
                  )
                }
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-200 hover:bg-slate-800 disabled:opacity-50"
              >
                Select All Approved (
                {
                  filteredJobs.filter((j) =>
                    ["approved", "drafted", "review_failed", "ready_to_sync"].includes(j.status)
                  ).length
                }
                )
              </button>
              {selectedBatchIds.length > 0 && (
                <button
                  type="button"
                  onClick={() => setSelectedBatchIds([])}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-400 hover:bg-slate-800"
                >
                  Clear
                </button>
              )}
            </div>
            {selectedBatchIds.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    const ids = [...selectedBatchIds];
                    setSelectedBatchIds([]);
                    await onQueueBatchPhaseB(ids, 3);
                  }}
                  className="rounded-lg border border-sky-700/70 bg-sky-950/70 px-3 py-1.5 font-semibold text-sky-200 hover:bg-sky-900/70 disabled:opacity-50"
                >
                  Batch Red-Team Gate ({selectedBatchIds.length})
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    const ids = [...selectedBatchIds];
                    setSelectedBatchIds([]);
                    await onQueueBatchPhaseB(ids, 2);
                  }}
                  className="rounded-lg bg-indigo-600 px-3.5 py-1.5 font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                >
                  {selectedBatchIds.some((id) => jobs.find((j) => j.id === id)?.status === "discovered")
                    ? `Approve & Queue Phase B (${selectedBatchIds.length}) →`
                    : `Configure Batch B1 + B2 (${selectedBatchIds.length}) →`}
                </button>
              </div>
            )}
          </div>
        )}

        {filteredJobs.map((job) => {
          const isOpen = Boolean(expandedJobs[job.id]);
          const hasPortalUrl = isSafeHttpUrl(job.url);
          const fitEntries = Object.entries(job.fit_breakdown || {});
          const dte = typeof job.days_to_expiry === "number" ? job.days_to_expiry : null;
          const isSelectedForBatch = selectedBatchIds.includes(job.id);
          return (
            <div key={job.id} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {bucketTab === "open" && onQueueBatchPhaseB && (
                      <input
                        type="checkbox"
                        checked={isSelectedForBatch}
                        onChange={() => toggleBatchId(job.id)}
                        title="Select for Batch Phase B1 + B2"
                        className="accent-indigo-500"
                      />
                    )}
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
                    {job.status === "applied" && job.applied_date && (
                      <span
                        className={`rounded px-2 py-0.5 text-xs font-semibold ${
                          typeof job.days_since_applied === "number" && job.days_since_applied >= 7
                            ? "bg-amber-950 text-amber-300 ring-1 ring-amber-500/40"
                            : "bg-emerald-950 text-emerald-300"
                        }`}
                      >
                        Applied {job.applied_date}
                        {typeof job.days_since_applied === "number"
                          ? job.days_since_applied === 0
                            ? " (Today)"
                            : ` (${job.days_since_applied}d ago${job.days_since_applied >= 7 ? " • Follow-up due" : ""})`
                          : ""}
                      </span>
                    )}
                    {dte !== null && (
                      <span
                        className={`rounded px-2 py-0.5 text-xs font-semibold ${
                          dte === 0
                            ? "bg-rose-950 text-rose-300 ring-1 ring-rose-500/40"
                            : dte > 0 && dte <= 3
                              ? "bg-amber-950 text-amber-300 ring-1 ring-amber-500/40"
                              : dte > 3
                                ? "bg-sky-950 text-sky-300"
                                : "bg-slate-800 text-slate-500"
                        }`}
                      >
                        {dte === 0
                          ? `Closing Today (${job.expiry_date})`
                          : dte > 0
                            ? `Apply by ${job.expiry_date} (${dte}d left)`
                            : `Expired (${job.expiry_date})`}
                      </span>
                    )}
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
                      Discovered: <strong className="text-slate-200">{job.discovery_date || job.posted_date || "-"}</strong>
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
                    <span>{job.verification_status}</span>
                    <span>•</span>
                    <span>Portal: {job.portal}</span>
                    <span>•</span>
                    <span>Source: {job.discovery_source || "native"}</span>
                    {job.mcp_run?.tool && (
                      <>
                        <span>•</span>
                        <span>
                          MCP: {job.mcp_run.tool} [{job.mcp_run.status || "ok"}]
                          {typeof job.mcp_run.latency_ms === "number" ? ` ${job.mcp_run.latency_ms}ms` : ""}
                        </span>
                      </>
                    )}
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
                            disabled={
                              busy ||
                              [
                                "discarded",
                                "applied",
                                "synced",
                                "ready_to_sync",
                                "prefilled_awaiting_submit",
                              ].includes(job.status)
                            }
                            title={
                              [
                                "discarded",
                                "applied",
                                "synced",
                                "ready_to_sync",
                                "prefilled_awaiting_submit",
                              ].includes(job.status)
                                ? "Fetch Live JD is disabled on discarded and post-application jobs"
                                : "Fetch live JD from portal URL"
                            }
                            onClick={() => onFetchJd(job.id)}
                            className="inline-flex items-center gap-1 rounded border border-indigo-700/70 bg-indigo-950/70 px-2.5 py-1 text-[11px] font-medium text-indigo-200 hover:bg-indigo-900/70 disabled:cursor-not-allowed disabled:opacity-50"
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
                {job.status !== "applied" && (
                  <>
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
                    {job.status !== "discarded" && (
                      <button
                        onClick={() => onDecision(job.id, "discard")}
                        disabled={busy}
                        className="inline-flex items-center gap-1 rounded-lg bg-rose-800/80 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-700"
                      >
                        <Trash2 className="h-3.5 w-3.5" /> Discard
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
