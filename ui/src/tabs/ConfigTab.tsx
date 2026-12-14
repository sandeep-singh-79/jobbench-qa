import React, { useEffect, useState } from "react";
import { Globe, KeyRound, Plus, Save, Shield, Trash2 } from "lucide-react";

interface Props {
  config: any;
  permissions: any[];
  onSaveThresholds: (payload: Record<string, unknown>) => Promise<void>;
  onSaveCredentials: (portal: string, email: string, password: string) => Promise<void>;
  onDeleteCredentials: (portal: string) => Promise<void>;
  onUpsertPortal: (payload: Record<string, unknown>) => Promise<void>;
  onDeletePortal: (portal: string) => Promise<void>;
  busy: boolean;
}

export const ConfigTab: React.FC<Props> = ({
  config,
  permissions,
  onSaveThresholds,
  onSaveCredentials,
  onDeleteCredentials,
  onUpsertPortal,
  onDeletePortal,
  busy,
}) => {
  const [threshold, setThreshold] = useState(7.0);
  const [maxLoops, setMaxLoops] = useState(2);
  const [dryRun, setDryRun] = useState(false);

  // Local-only credential entry state (never persisted in browser storage)
  const [credPortal, setCredPortal] = useState("linkedin");
  const [credEmail, setCredEmail] = useState("");
  const [credPassword, setCredPassword] = useState("");

  // Custom portal builder state
  const [portalName, setPortalName] = useState("");
  const [portalDriver, setPortalDriver] = useState<"bs4" | "ego-lite">("bs4");
  const [portalAuthMode, setPortalAuthMode] = useState<
    "public" | "browser_session" | "browser_session_or_local_env"
  >("public");
  const [portalUrls, setPortalUrls] = useState("");
  const [portalRpm, setPortalRpm] = useState(12);

  useEffect(() => {
    if (config) {
      setThreshold(config.review_gate?.review_threshold ?? 7.0);
      setMaxLoops(config.review_gate?.max_review_loops ?? 2);
      setDryRun(Boolean(config.app?.dry_run));
    }
  }, [config]);

  if (!config) {
    return <div className="p-6 text-slate-400">Loading config...</div>;
  }

  const portalNames = Object.keys(config.portals || {});
  const credStatusMap = config.portal_credentials_status || {};

  const handleCredSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!credEmail.trim() || !credPassword) return;
    await onSaveCredentials(credPortal, credEmail.trim(), credPassword);
    setCredEmail("");
    setCredPassword("");
  };

  const handlePortalSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!portalName.trim()) return;
    const urls = portalUrls
      .split(/[\n,]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    await onUpsertPortal({
      name: portalName.trim(),
      driver: portalDriver,
      fallback_driver: portalDriver === "bs4" ? "ego-lite" : "bs4",
      auth_mode: portalAuthMode,
      search_urls: urls,
      rate_limit_rpm: portalRpm,
      enabled: true,
    });
    setPortalName("");
    setPortalUrls("");
  };

  return (
    <div className="space-y-6">
      {/* Local-Only Portal Credentials Setup + Custom Portals */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form
          onSubmit={handleCredSubmit}
          className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4"
        >
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
              <KeyRound className="h-4 w-4 text-emerald-400" /> Local-Only Portal Credentials Vault
            </h3>
            <p className="mt-1 text-slate-400">
              Saved locally to gitignored <code>config/credentials.local.yaml</code> (<code>chmod 600</code>). Never
              synced online, committed, or sent to LLMs.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="text-slate-400">Portal</span>
              <select
                value={credPortal}
                onChange={(e) => setCredPortal(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              >
                {Array.from(new Set([...portalNames, ...Object.keys(credStatusMap)])).map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Email / Username</span>
              <input
                type="text"
                value={credEmail}
                onChange={(e) => setCredEmail(e.target.value)}
                placeholder="you@example.com"
                autoComplete="off"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Password</span>
              <input
                type="password"
                value={credPassword}
                onChange={(e) => setCredPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete="new-password"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
          </div>

          <button
            type="submit"
            disabled={busy || !credEmail.trim() || !credPassword}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" /> Save Local Credentials
          </button>

          <div className="space-y-1.5 pt-2">
            {Object.entries(credStatusMap).map(([portal, st]: [string, any]) => {
              const isSet = st.email_status === "SET" && st.password_status === "SET";
              return (
                <div key={portal} className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-2">
                  <div>
                    <span className="font-semibold uppercase text-white">{portal}</span>
                    <span className="ml-2 font-mono text-slate-400">
                      Email: {st.email_status} • Password: {st.password_status}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded px-2 py-0.5 font-semibold ${
                        isSet ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"
                      }`}
                    >
                      {isSet ? "SET" : "NOT SET"}
                    </span>
                    {isSet && (
                      <button
                        type="button"
                        onClick={() => onDeleteCredentials(portal)}
                        disabled={busy}
                        title={`Clear ${portal} credentials`}
                        className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </form>

        {/* Dynamic Portal Builder */}
        <form
          onSubmit={handlePortalSubmit}
          className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4"
        >
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Globe className="h-4 w-4 text-sky-400" /> Add / Configure Scrape Portals
            </h3>
            <p className="mt-1 text-slate-400">
              Add new job boards or career portals (e.g. <code>instahyre</code>, <code>wellfound</code>,{" "}
              <code>cutshort</code>) into local <code>config/config.yaml</code>.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="text-slate-400">Portal Name / Slug</span>
              <input
                type="text"
                value={portalName}
                onChange={(e) => setPortalName(e.target.value)}
                placeholder="instahyre"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Primary Driver</span>
              <select
                value={portalDriver}
                onChange={(e) => setPortalDriver(e.target.value as "bs4" | "ego-lite")}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              >
                <option value="bs4">bs4 (httpx + BeautifulSoup)</option>
                <option value="ego-lite">ego-lite (Browser Space)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Auth Mode</span>
              <select
                value={portalAuthMode}
                onChange={(e) => setPortalAuthMode(e.target.value as any)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              >
                <option value="public">public</option>
                <option value="browser_session">browser_session</option>
                <option value="browser_session_or_local_env">browser_session_or_local_env</option>
              </select>
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <label className="space-y-1 sm:col-span-3">
              <span className="text-slate-400">Search URLs (https://..., comma or newline separated)</span>
              <input
                type="text"
                value={portalUrls}
                onChange={(e) => setPortalUrls(e.target.value)}
                placeholder="https://www.instahyre.com/search-jobs/?designation=Test+Architect"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Rate Limit (RPM)</span>
              <input
                type="number"
                min={1}
                max={120}
                value={portalRpm}
                onChange={(e) => setPortalRpm(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
          </div>

          <button
            type="submit"
            disabled={busy || !portalName.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-4 py-2 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" /> Add / Update Portal
          </button>

          <div className="max-h-48 space-y-1.5 overflow-auto pt-2">
            {Object.entries(config.portals || {}).map(([name, p]: [string, any]) => (
              <div key={name} className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-2">
                <div className="truncate pr-2">
                  <span className="font-semibold text-white">{name}</span>
                  <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-sky-300">
                    {p.driver}
                  </span>
                  <span className="ml-2 text-slate-400">{p.auth_mode}</span>
                </div>
                {name !== "direct_ats" && (
                  <button
                    type="button"
                    onClick={() => onDeletePortal(name)}
                    disabled={busy}
                    title={`Remove ${name}`}
                    className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </form>
      </div>

      {/* Thresholds Editor */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
        <h3 className="mb-4 text-sm font-semibold text-white">Review Gate & Runtime Controls</h3>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 text-xs">
          <label className="space-y-1">
            <span className="text-slate-400">Recruiter Review Threshold (/10)</span>
            <input
              type="number"
              step="0.5"
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Max Review Loops</span>
            <input
              type="number"
              min={1}
              max={5}
              value={maxLoops}
              onChange={(e) => setMaxLoops(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
            />
          </label>
          <label className="flex items-center gap-2 pt-5">
            <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
            <span className="text-slate-300">Enable Dry-Run Mock Mode</span>
          </label>
        </div>
        <button
          onClick={() =>
            onSaveThresholds({ review_threshold: threshold, max_review_loops: maxLoops, dry_run: dryRun })
          }
          disabled={busy}
          className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
        >
          <Save className="h-3.5 w-3.5" /> Save Thresholds to config.yaml
        </button>
      </div>

      {/* Tier Routing */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-3">
        <h3 className="text-sm font-semibold text-white">Tier Routing & Fallback Chains</h3>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {Object.entries(config.tiers || {}).map(([tier, tcfg]: [string, any]) => (
            <div key={tier} className="rounded-lg bg-slate-950/70 p-3">
              <div className="font-semibold uppercase text-indigo-400">{tier}</div>
              <div className="mt-1 text-white">Primary: {tcfg.primary}</div>
              <div className="mt-1 text-slate-400">Fallbacks: {(tcfg.fallback_chain || []).join(" → ")}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Read-Only Least-Privilege Tool Matrix */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
          <Shield className="h-4 w-4 text-amber-400" /> Least-Privilege Tool Matrix (Read-Only)
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-2 pr-4">Role / Skill</th>
                <th className="py-2 pr-4">Hermes Toolsets</th>
                <th className="py-2 pr-4">Allowed Actions</th>
                <th className="py-2">Explicitly Denied</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {permissions.map((row) => (
                <tr key={row.role}>
                  <td className="py-2.5 pr-4 font-mono font-semibold text-white">{row.role}</td>
                  <td className="py-2.5 pr-4 font-mono text-sky-300">
                    {row.hermes_toolsets.length ? row.hermes_toolsets.join(", ") : "[] (tool-free)"}
                  </td>
                  <td className="py-2.5 pr-4 text-emerald-300">{row.allowed_actions.join(", ")}</td>
                  <td className="py-2.5 text-rose-300">{row.denied_actions.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
