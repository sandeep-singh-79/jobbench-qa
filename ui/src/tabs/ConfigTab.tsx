import React, { useEffect, useState } from "react";
import { Cpu, Globe, KeyRound, Loader2, LogIn, Plus, Save, Shield, Trash2 } from "lucide-react";
import { pollUntil } from "../api";
import { SegmentedToggle } from "../components/SegmentedToggle";
import { VaultControlPanel, VaultStatusBadge } from "../components/VaultControls";

interface Props {
  config: any;
  permissions: any[];
  onSaveThresholds: (payload: Record<string, unknown>) => Promise<void>;
  onSaveCredentials: (
    portal: string,
    email: string,
    password: string,
    passphrase?: string,
    rememberInKeyring?: boolean
  ) => Promise<void>;
  onSetupVault: (passphrase: string, currentPassphrase?: string, rememberInKeyring?: boolean) => Promise<void>;
  onUnlockVault: (passphrase: string, rememberInKeyring?: boolean) => Promise<void>;
  onLockVault: (clearKeyringSlot?: boolean) => Promise<void>;
  onTestCredentials: (portal: string) => Promise<any>;
  onDeleteCredentials: (portal: string) => Promise<void>;
  onSaveProviderKey: (
    provider: string,
    apiKey: string,
    passphrase?: string,
    rememberInKeyring?: boolean
  ) => Promise<void>;
  onDeleteProviderKey: (provider: string) => Promise<void>;
  onTestProviderKey: (provider: string) => Promise<any>;
  onUpsertPortal: (payload: Record<string, unknown>) => Promise<void>;
  onDeletePortal: (portal: string) => Promise<void>;
  onUpsertMcpServer: (payload: Record<string, unknown>) => Promise<boolean>;
  onDeleteMcpServer: (serverId: string) => Promise<void>;
  onTestMcpServer: (serverId: string) => Promise<any>;
  onSaveMcpEnvKey: (key: string, value: string, passphrase?: string, rememberInKeyring?: boolean) => Promise<void>;
  onDeleteMcpEnvKey: (key: string) => Promise<void>;
  onTestMcpEnvKey: (key: string) => Promise<any>;
  onSetGoogleBackend: (backend: "auto" | "cli" | "api") => Promise<void>;
  onStartGoogleOAuth: (payload: { raw_json?: string; client_id?: string; client_secret?: string }) => Promise<any>;
  onDisconnectGoogleOAuth: () => Promise<void>;
  onRefreshConfig: () => Promise<void>;
  busy: boolean;
}

export const ConfigTab: React.FC<Props> = ({
  config,
  permissions,
  onSaveThresholds,
  onSaveCredentials,
  onSetupVault,
  onUnlockVault,
  onLockVault,
  onTestCredentials,
  onDeleteCredentials,
  onSaveProviderKey,
  onDeleteProviderKey,
  onTestProviderKey,
  onUpsertPortal,
  onDeletePortal,
  onUpsertMcpServer,
  onDeleteMcpServer,
  onTestMcpServer,
  onSaveMcpEnvKey,
  onDeleteMcpEnvKey,
  onTestMcpEnvKey,
  onSetGoogleBackend,
  onStartGoogleOAuth,
  onDisconnectGoogleOAuth,
  onRefreshConfig,
  busy,
}) => {
  const [threshold, setThreshold] = useState(7.0);
  const [maxLoops, setMaxLoops] = useState(2);
  const [dryRun, setDryRun] = useState(false);
  const [atsDirectOnlyDiscovery, setAtsDirectOnlyDiscovery] = useState(false);

  // Budget guardrails state
  const [budgetEnabled, setBudgetEnabled] = useState(true);
  const [dailyCap, setDailyCap] = useState(5.0);
  const [monthlyCap, setMonthlyCap] = useState(50.0);
  const [maxJobTokens, setMaxJobTokens] = useState(40000);
  const [softPct, setSoftPct] = useState(80);
  const [hardStop, setHardStop] = useState(true);

  // Local-only credential & dual-slot encrypted vault state (never persisted in browser storage)
  const [credPortal, setCredPortal] = useState("linkedin");
  const [credEmail, setCredEmail] = useState("");
  const [credPassword, setCredPassword] = useState("");
  const [rememberInKeyring, setRememberInKeyring] = useState(true);
  const [testingPortal, setTestingPortal] = useState<string | null>(null);
  const [credTestResults, setCredTestResults] = useState<Record<string, any>>({});

  // Local-only AI provider API key state (stored in encrypted vault when initialized, never browser storage)
  const [keyProvider, setKeyProvider] = useState("9router");
  const [providerApiKey, setProviderApiKey] = useState("");
  const [testingProvider, setTestingProvider] = useState<string | null>(null);
  const [providerTestResults, setProviderTestResults] = useState<Record<string, any>>({});

  // Custom portal builder state
  const [portalName, setPortalName] = useState("");
  const [portalDriver, setPortalDriver] = useState<"bs4" | "ego-lite">("bs4");
  const [portalAuthMode, setPortalAuthMode] = useState<
    "public" | "browser_session" | "browser_session_or_local_env"
  >("public");
  const [portalSourceClass, setPortalSourceClass] = useState<"direct_ats" | "job_board" | "aggregator" | "other">(
    "job_board"
  );
  const [portalUrls, setPortalUrls] = useState("");
  const [portalRpm, setPortalRpm] = useState(12);

  // MCP server builder state
  const [mcpId, setMcpId] = useState("");
  const [mcpEditingOriginalId, setMcpEditingOriginalId] = useState<string | null>(null);
  const [mcpCommand, setMcpCommand] = useState("");
  const [mcpArgs, setMcpArgs] = useState("");
  const [mcpCwd, setMcpCwd] = useState("");
  const [mcpEnvRefs, setMcpEnvRefs] = useState("");
  const [mcpAllowedRoles, setMcpAllowedRoles] = useState("job-discovery-triage");
  const [mcpAllowedPhases, setMcpAllowedPhases] = useState("discover");
  const [mcpAllowedTools, setMcpAllowedTools] = useState("plan_search,find_jobs,verify_jobs");
  const [mcpTimeoutSeconds, setMcpTimeoutSeconds] = useState(10);
  const [mcpMaxOutputBytes, setMcpMaxOutputBytes] = useState(200000);
  const [mcpSearchOrder, setMcpSearchOrder] = useState("tavily,firecrawl,serpapi,searxng");
  const [mcpFailoverOnEmpty, setMcpFailoverOnEmpty] = useState(false);
  const [mcpFirecrawlMaxLimit, setMcpFirecrawlMaxLimit] = useState(10);
  const [mcpRequireSearxngJson, setMcpRequireSearxngJson] = useState(true);
  const [mcpEnabled, setMcpEnabled] = useState(true);
  const [testingMcp, setTestingMcp] = useState<string | null>(null);
  const [mcpTestResults, setMcpTestResults] = useState<Record<string, any>>({});
  const [mcpEnvKey, setMcpEnvKey] = useState("");
  const [mcpEnvValue, setMcpEnvValue] = useState("");
  const [testingMcpEnv, setTestingMcpEnv] = useState<string | null>(null);
  const [mcpEnvTestResults, setMcpEnvTestResults] = useState<Record<string, any>>({});

  // Google Drive & Sheets standalone OAuth state (tokens stored encrypted in vault)
  const [googleJsonText, setGoogleJsonText] = useState("");
  const [googleClientId, setGoogleClientId] = useState("");
  const [googleClientSecret, setGoogleClientSecret] = useState("");
  const [googleFlowMsg, setGoogleFlowMsg] = useState("");
  const [googleConnecting, setGoogleConnecting] = useState(false);

  useEffect(() => {
    if (config) {
      setThreshold(config.review_gate?.review_threshold ?? 7.0);
      setMaxLoops(config.review_gate?.max_review_loops ?? 2);
      setDryRun(Boolean(config.app?.dry_run));
      setAtsDirectOnlyDiscovery(Boolean(config.app?.ats_direct_only_discovery));
      setBudgetEnabled(config.budget?.enabled ?? true);
      setDailyCap(config.budget?.daily_usd_cap ?? 5.0);
      setMonthlyCap(config.budget?.monthly_usd_cap ?? 50.0);
      setMaxJobTokens(config.budget?.max_tokens_per_job ?? 40000);
      setSoftPct(Math.round((config.budget?.soft_downgrade_pct ?? 0.8) * 100));
      setHardStop(config.budget?.hard_stop_at_cap ?? true);
    }
  }, [config]);

  if (!config) {
    return <div className="p-6 text-slate-400">Loading config...</div>;
  }

  const portalNames = Object.keys(config.portals || {});
  const credStatusMap = config.portal_credentials_status || {};
  const googleOAuth = config.google_oauth_status || {
    configured_backend: config.google_drive?.backend || "auto",
    resolved_backend: "cli",
    cli_available: false,
    vault_initialized: false,
    vault_locked: false,
    client_configured: false,
    connected: false,
    client_id_masked: "",
    email: "",
  };
  const vaultStatus = config.vault_status || {
    initialized: false,
    unlocked: false,
    locked: false,
    keyring_slot_present: false,
    keyring_available: false,
    plaintext_legacy_count: 0,
    plaintext_provider_key_count: 0,
    vault_file: "config/credentials.local.enc",
  };
  const migrationParts = [
    vaultStatus.plaintext_legacy_count > 0 ? `${vaultStatus.plaintext_legacy_count} plaintext portal entry` : "",
    (vaultStatus.plaintext_provider_key_count || 0) > 0
      ? `${vaultStatus.plaintext_provider_key_count} .env API key`
      : "",
  ].filter(Boolean);
  const migrationSummary = migrationParts.length > 0 ? `auto-migrates ${migrationParts.join(" & ")}` : undefined;
  const providerHealthMap = config.provider_health || {};
  const keyedProviders = Object.entries(providerHealthMap).filter(
    ([name, info]: [string, any]) => name !== "mock" && Boolean(info?.key_env)
  );

  const handleProviderKeySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!providerApiKey.trim()) return;
    await onSaveProviderKey(keyProvider, providerApiKey.trim(), undefined, rememberInKeyring);
    setProviderApiKey("");
  };

  const handleCredSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!credEmail.trim() || !credPassword) return;
    await onSaveCredentials(credPortal, credEmail.trim(), credPassword, undefined, rememberInKeyring);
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
      source_class: portalSourceClass,
      search_urls: urls,
      rate_limit_rpm: portalRpm,
      enabled: true,
    });
    setPortalName("");
    setPortalUrls("");
    setPortalSourceClass("job_board");
  };

  const handleMcpSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mcpId.trim() || !mcpCommand.trim()) return;
    const args = mcpArgs
      .split(/\r?\n|,/)
      .map((v) => v.trim())
      .filter(Boolean);
    const envRefs = mcpEnvRefs
      .split(/\r?\n|,/)
      .map((v) => v.trim())
      .filter(Boolean);
    const allowedRoles = mcpAllowedRoles
      .split(/\r?\n|,/)
      .map((v) => v.trim().toLowerCase())
      .filter(Boolean);
    const allowedPhases = mcpAllowedPhases
      .split(/\r?\n|,/)
      .map((v) => v.trim().toLowerCase())
      .filter(Boolean);
    const allowedTools = mcpAllowedTools
      .split(/\r?\n|,/)
      .map((v) => v.trim())
      .filter(Boolean);
    const searchProviderOrder = mcpSearchOrder
      .split(/\r?\n|,/)
      .map((v) => v.trim().toLowerCase())
      .filter(Boolean);
    const saved = await onUpsertMcpServer({
      id: mcpId.trim(),
      transport: "stdio",
      command: mcpCommand.trim(),
      args,
      cwd: mcpCwd.trim(),
      env_refs: envRefs,
      allowed_roles: allowedRoles,
      allowed_phases: allowedPhases.length ? allowedPhases : ["discover"],
      allowed_tools: allowedTools,
      timeout_seconds: mcpTimeoutSeconds,
      max_output_bytes: mcpMaxOutputBytes,
      search_provider_order: searchProviderOrder.length
        ? searchProviderOrder
        : ["tavily", "firecrawl", "serpapi", "searxng"],
      failover_on_empty_results: mcpFailoverOnEmpty,
      firecrawl_max_limit: mcpFirecrawlMaxLimit,
      require_searxng_json: mcpRequireSearxngJson,
      enabled: mcpEnabled,
      replace_existing: Boolean(mcpEditingOriginalId),
    });
    if (!saved) return;
    setMcpId("");
    setMcpEditingOriginalId(null);
    setMcpCommand("");
    setMcpArgs("");
    setMcpCwd("");
    setMcpEnvRefs("");
    setMcpAllowedRoles("job-discovery-triage");
    setMcpAllowedPhases("discover");
    setMcpAllowedTools("plan_search,find_jobs,verify_jobs");
    setMcpTimeoutSeconds(10);
    setMcpMaxOutputBytes(200000);
    setMcpSearchOrder("tavily,firecrawl,serpapi,searxng");
    setMcpFailoverOnEmpty(false);
    setMcpFirecrawlMaxLimit(10);
    setMcpRequireSearxngJson(true);
    setMcpEnabled(true);
  };

  const handleMcpEnvSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mcpEnvKey.trim() || !mcpEnvValue.trim()) return;
    await onSaveMcpEnvKey(mcpEnvKey.trim(), mcpEnvValue.trim(), undefined, rememberInKeyring);
    setMcpEnvValue("");
  };

  return (
    <div className="space-y-6">
      {/* Local-Only Portal Credentials Setup + Custom Portals */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
                <KeyRound className="h-4 w-4 text-emerald-400" /> Encrypted Portal Credentials Vault
              </h3>
              <p className="mt-1 text-slate-400">
                Dual-slot AES-256-GCM vault (<code>{vaultStatus.vault_file}</code>, <code>chmod 600</code>): portable
                Master Passphrase + optional OS Keychain cache. Never sent to LLMs or synced online.
              </p>
            </div>
            <VaultStatusBadge vaultStatus={vaultStatus} />
          </div>

          {/* Vault Passphrase Setup / Unlock / Lock Panel */}
          <VaultControlPanel
            vaultStatus={vaultStatus}
            busy={busy}
            rememberInKeyring={rememberInKeyring}
            onChangeRememberInKeyring={setRememberInKeyring}
            onSetupVault={onSetupVault}
            onUnlockVault={onUnlockVault}
            onLockVault={onLockVault}
            migrationSummary={migrationSummary}
          />

          <form onSubmit={handleCredSubmit} className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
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
            disabled={busy || vaultStatus.locked || !credEmail.trim() || !credPassword}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" /> Save Local Credentials
          </button>
          </form>

          <div className="space-y-1.5 pt-2">
            {Object.entries(credStatusMap).map(([portal, st]: [string, any]) => {
              const isLocked = st.password_status === "LOCKED";
              const isSet = st.email_status === "SET" && st.password_status === "SET";
              const testRes = credTestResults[portal];
              const isTesting = testingPortal === portal;
              return (
                <div key={portal} className="rounded-lg bg-slate-950/70 px-3 py-2 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <div>
                      <span className="font-semibold uppercase text-white">{portal}</span>
                      <span className="ml-2 font-mono text-slate-400">
                        Email: {st.email_status} • Password: {st.password_status}
                      </span>
                      {st.source && st.source !== "none" && (
                        <span className="ml-2 font-mono text-[10px] text-slate-500">[{st.source}]</span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded px-2 py-0.5 font-semibold ${
                          isLocked
                            ? "bg-rose-950 text-rose-300"
                            : isSet
                              ? "bg-emerald-950 text-emerald-300"
                              : "bg-amber-950 text-amber-300"
                        }`}
                      >
                        {isLocked ? "LOCKED" : isSet ? "SET" : "NOT SET"}
                      </span>
                      {isSet && (
                        <>
                          <button
                            type="button"
                            disabled={busy || isTesting}
                            onClick={async () => {
                              setTestingPortal(portal);
                              try {
                                const res = await onTestCredentials(portal);
                                if (res) {
                                  setCredTestResults((prev) => ({ ...prev, [portal]: res }));
                                }
                              } finally {
                                setTestingPortal(null);
                              }
                            }}
                            title={`Test sign-in using saved ${portal} credentials`}
                            className="inline-flex items-center gap-1 rounded border border-sky-700/70 bg-sky-950/70 px-2 py-0.5 text-[11px] font-medium text-sky-200 hover:bg-sky-900/70 disabled:opacity-50"
                          >
                            {isTesting ? (
                              <Loader2 className="h-3 w-3 animate-spin" />
                            ) : (
                              <LogIn className="h-3 w-3" />
                            )}
                            Test Sign-In
                          </button>
                          <button
                            type="button"
                            onClick={() => onDeleteCredentials(portal)}
                            disabled={busy || isTesting}
                            title={`Clear ${portal} credentials`}
                            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                  {testRes && (
                    <div
                      className={`rounded px-2 py-1 text-[11px] ${
                        testRes.ok
                          ? "bg-emerald-950/60 text-emerald-300"
                          : "bg-amber-950/60 text-amber-300"
                      }`}
                    >
                      <span className="font-mono font-semibold">[{testRes.status}]</span>{" "}
                      {testRes.message}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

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

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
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
            <label className="space-y-1">
              <span className="text-slate-400">Source Class</span>
              <select
                value={portalSourceClass}
                onChange={(e) => setPortalSourceClass(e.target.value as any)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              >
                <option value="job_board">job_board</option>
                <option value="direct_ats">direct_ats</option>
                <option value="aggregator">aggregator</option>
                <option value="other">other</option>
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

          <div className="pt-2">
            <div className="mb-2 text-[11px] text-slate-400">
              Configured portals: {Object.keys(config.portals || {}).length}
            </div>
            <div className="space-y-1.5">
              {Object.entries(config.portals || {})
                .sort(([a], [b]) => a.localeCompare(b))
                .map(([name, p]: [string, any]) => (
              <div key={name} className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-2">
                <div className="truncate pr-2">
                  <span className="font-semibold text-white">{name}</span>
                  <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-sky-300">
                    {p.driver}
                  </span>
                  <span className="ml-2 text-slate-400">{p.auth_mode}</span>
                  <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-violet-300">
                    {p.source_class || "job_board"}
                  </span>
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
          </div>
        </form>
      </div>

      {/* MCP Server Registry (stdio-only, Discovery pilot) */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <Cpu className="h-4 w-4 text-violet-400" /> MCP Discovery Servers (stdio)
          </h3>
          <p className="mt-1 text-slate-400">
            Register and test external MCP discovery servers for Phase A. This release supports stdio transport only.
          </p>
          <p className="mt-1 text-[11px] text-amber-300">
            Policy is deny-by-default. Enabled servers must define explicit allowed roles, phases, and tools.
          </p>
        </div>

        <form onSubmit={handleMcpSubmit} className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="text-slate-400">Server ID / Slug</span>
              <input
                type="text"
                value={mcpId}
                onChange={(e) => setMcpId(e.target.value)}
                placeholder="briansjobsearch"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-slate-400">Command</span>
              <input
                type="text"
                value={mcpCommand}
                onChange={(e) => setMcpCommand(e.target.value)}
                placeholder="npx"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="text-slate-400">Args (comma/newline)</span>
              <input
                type="text"
                value={mcpArgs}
                onChange={(e) => setMcpArgs(e.target.value)}
                placeholder="-y,briansjobsearch-mcp"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">CWD (optional)</span>
              <input
                type="text"
                value={mcpCwd}
                onChange={(e) => setMcpCwd(e.target.value)}
                placeholder="/abs/path (optional)"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Timeout (seconds)</span>
              <input
                type="number"
                min={1}
                max={120}
                step={1}
                value={mcpTimeoutSeconds}
                onChange={(e) => setMcpTimeoutSeconds(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Max Output (bytes)</span>
              <input
                type="number"
                min={4096}
                max={5000000}
                step={1024}
                value={mcpMaxOutputBytes}
                onChange={(e) => setMcpMaxOutputBytes(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Firecrawl Max Limit</span>
              <input
                type="number"
                min={1}
                max={10}
                step={1}
                value={mcpFirecrawlMaxLimit}
                onChange={(e) => setMcpFirecrawlMaxLimit(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="text-slate-400">Env Refs (comma/newline)</span>
              <input
                type="text"
                value={mcpEnvRefs}
                onChange={(e) => setMcpEnvRefs(e.target.value)}
                placeholder="TAVILY_API_KEY,FIRECRAWL_API_KEY,SERPAPI_API_KEY,SEARXNG_URL"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Search Provider Order (comma/newline)</span>
              <input
                type="text"
                value={mcpSearchOrder}
                onChange={(e) => setMcpSearchOrder(e.target.value)}
                placeholder="tavily,firecrawl,serpapi,searxng"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Allowed Roles (comma/newline)</span>
              <input
                type="text"
                value={mcpAllowedRoles}
                onChange={(e) => setMcpAllowedRoles(e.target.value)}
                placeholder="job-discovery-triage"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Allowed Phases (comma/newline)</span>
              <input
                type="text"
                value={mcpAllowedPhases}
                onChange={(e) => setMcpAllowedPhases(e.target.value)}
                placeholder="discover"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Allowed Tools (comma/newline)</span>
              <input
                type="text"
                value={mcpAllowedTools}
                onChange={(e) => setMcpAllowedTools(e.target.value)}
                placeholder="plan_search,find_jobs,verify_jobs"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="inline-flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={mcpEnabled}
                onChange={(e) => setMcpEnabled(e.target.checked)}
                className="h-4 w-4 rounded border-slate-700 bg-slate-950 text-violet-500"
              />
              Enabled
            </label>
            <label className="inline-flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={mcpFailoverOnEmpty}
                onChange={(e) => setMcpFailoverOnEmpty(e.target.checked)}
                className="h-4 w-4 rounded border-slate-700 bg-slate-950 text-violet-500"
              />
              Fail over on empty results
            </label>
            <label className="inline-flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={mcpRequireSearxngJson}
                onChange={(e) => setMcpRequireSearxngJson(e.target.checked)}
                className="h-4 w-4 rounded border-slate-700 bg-slate-950 text-violet-500"
              />
              Require SearXNG JSON probe when tier 4 enabled
            </label>
          </div>

          <button
            type="submit"
            disabled={
              busy ||
              !mcpId.trim() ||
              !mcpCommand.trim() ||
              (mcpEnabled && (!mcpAllowedRoles.trim() || !mcpAllowedPhases.trim() || !mcpAllowedTools.trim()))
            }
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-4 py-2 font-semibold text-white hover:bg-violet-500 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" /> {mcpEditingOriginalId ? "Save MCP Server Changes" : "Add MCP Server"}
          </button>
          {mcpEditingOriginalId && (
            <button
              type="button"
              onClick={() => {
                setMcpEditingOriginalId(null);
                setMcpId("");
                setMcpCommand("");
                setMcpArgs("");
                setMcpCwd("");
                setMcpEnvRefs("");
                setMcpAllowedRoles("job-discovery-triage");
                setMcpAllowedPhases("discover");
                setMcpAllowedTools("plan_search,find_jobs,verify_jobs");
                setMcpTimeoutSeconds(10);
                setMcpMaxOutputBytes(200000);
                setMcpSearchOrder("tavily,firecrawl,serpapi,searxng");
                setMcpFailoverOnEmpty(false);
                setMcpFirecrawlMaxLimit(10);
                setMcpRequireSearxngJson(true);
                setMcpEnabled(true);
              }}
              className="ml-2 inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-4 py-2 font-semibold text-slate-200 hover:bg-slate-800"
            >
              Cancel Edit
            </button>
          )}
        </form>

        <form onSubmit={handleMcpEnvSubmit} className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="text-slate-400">MCP Env Key</span>
              <input
                type="text"
                value={mcpEnvKey}
                onChange={(e) => setMcpEnvKey(e.target.value.toUpperCase())}
                placeholder="TAVILY_API_KEY"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-slate-400">Env Value</span>
              <input
                type="password"
                value={mcpEnvValue}
                onChange={(e) => setMcpEnvValue(e.target.value)}
                placeholder="Enter key value"
                autoComplete="new-password"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
          </div>
          <button
            type="submit"
            disabled={busy || vaultStatus.locked || !mcpEnvKey.trim() || !mcpEnvValue.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-700 px-3 py-1.5 font-semibold text-white hover:bg-violet-600 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" /> Save MCP Env Key
          </button>
        </form>

        <div className="max-h-56 space-y-1.5 overflow-auto pt-2">
          {Object.entries(config.mcp_servers || {}).map(([serverId, s]: [string, any]) => {
            const testRes = mcpTestResults[serverId] || (config.mcp_test_cache || {})[serverId];
            const isTesting = testingMcp === serverId;
            return (
              <div key={serverId} className="rounded-lg bg-slate-950/70 px-3 py-2 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="truncate pr-2">
                    <span className="font-semibold text-white">{serverId}</span>
                    <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-violet-300">
                      {s.transport}
                    </span>
                    <span className="ml-2 text-slate-400 truncate">{s.command}</span>
                    <span className="ml-2 text-[10px] text-slate-500">phases: {(s.allowed_phases || []).join(",") || "discover"}</span>
                    <span className="ml-2 text-[10px] text-slate-500">roles: {(s.allowed_roles || []).join(",") || "none"}</span>
                    <span className="ml-2 text-[10px] text-slate-500">tools: {(s.allowed_tools || []).length || 0}</span>
                    <span className="ml-2 text-[10px] text-slate-500">
                      providers: {(s.search_provider_order || ["tavily", "firecrawl", "serpapi", "searxng"]).join("→")}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span
                      className={`rounded px-2 py-0.5 font-semibold ${
                        s.enabled ? "bg-emerald-950 text-emerald-300" : "bg-slate-800 text-slate-300"
                      }`}
                    >
                      {s.enabled ? "ENABLED" : "DISABLED"}
                    </span>
                    <button
                      type="button"
                      disabled={busy || isTesting}
                      onClick={() => {
                        setMcpEditingOriginalId(serverId);
                        setMcpId(serverId);
                        setMcpCommand(String(s.command || ""));
                        setMcpArgs((s.args || []).join(","));
                        setMcpCwd(String(s.cwd || ""));
                        setMcpEnvRefs((s.env_refs || []).join(","));
                        setMcpAllowedRoles((s.allowed_roles || []).join(","));
                        setMcpAllowedPhases((s.allowed_phases || ["discover"]).join(","));
                        setMcpAllowedTools((s.allowed_tools || []).join(","));
                        setMcpTimeoutSeconds(Number(s.timeout_seconds || 10));
                        setMcpMaxOutputBytes(Number(s.max_output_bytes || 200000));
                        setMcpSearchOrder((s.search_provider_order || ["tavily", "firecrawl", "serpapi", "searxng"]).join(","));
                        setMcpFailoverOnEmpty(Boolean(s.failover_on_empty_results));
                        setMcpFirecrawlMaxLimit(Number(s.firecrawl_max_limit || 10));
                        setMcpRequireSearxngJson(Boolean(s.require_searxng_json ?? true));
                        setMcpEnabled(Boolean(s.enabled ?? true));
                      }}
                      className="inline-flex items-center gap-1 rounded border border-slate-700/70 bg-slate-900/70 px-2 py-0.5 text-[11px] text-slate-200 hover:bg-slate-800/70 disabled:opacity-50"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      disabled={busy || isTesting}
                      onClick={async () => {
                        await onUpsertMcpServer({
                          id: serverId,
                          transport: "stdio",
                          command: s.command || "",
                          args: s.args || [],
                          cwd: s.cwd || "",
                          env_refs: s.env_refs || [],
                          allowed_roles: s.allowed_roles || [],
                          allowed_phases: s.allowed_phases || ["discover"],
                          allowed_tools: s.allowed_tools || [],
                          timeout_seconds: Number(s.timeout_seconds || 10),
                          max_output_bytes: Number(s.max_output_bytes || 200000),
                          search_provider_order: s.search_provider_order || ["tavily", "firecrawl", "serpapi", "searxng"],
                          failover_on_empty_results: Boolean(s.failover_on_empty_results),
                          firecrawl_max_limit: Number(s.firecrawl_max_limit || 10),
                          require_searxng_json: Boolean(s.require_searxng_json ?? true),
                          enabled: !Boolean(s.enabled),
                          replace_existing: true,
                        });
                      }}
                      className="inline-flex items-center gap-1 rounded border border-slate-700/70 bg-slate-900/70 px-2 py-0.5 text-[11px] text-slate-200 hover:bg-slate-800/70 disabled:opacity-50"
                    >
                      {s.enabled ? "Disable" : "Enable"}
                    </button>
                    <button
                      type="button"
                      disabled={busy || isTesting}
                      onClick={async () => {
                        setTestingMcp(serverId);
                        try {
                          const res = await onTestMcpServer(serverId);
                          if (res) setMcpTestResults((prev) => ({ ...prev, [serverId]: res }));
                        } finally {
                          setTestingMcp(null);
                        }
                      }}
                      className="inline-flex items-center gap-1 rounded border border-violet-700/70 bg-violet-950/70 px-2 py-0.5 text-[11px] text-violet-200 hover:bg-violet-900/70 disabled:opacity-50"
                    >
                      {isTesting ? <Loader2 className="h-3 w-3 animate-spin" /> : "Test"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        if (window.confirm(`Delete MCP server '${serverId}'?`)) onDeleteMcpServer(serverId);
                      }}
                      disabled={busy || isTesting}
                      title={`Remove ${serverId}`}
                      className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
                {testRes && (
                  <div
                    className={`rounded px-2 py-1 text-[11px] ${
                      testRes.ok ? "bg-emerald-950/60 text-emerald-300" : "bg-amber-950/60 text-amber-300"
                    }`}
                  >
                    <span className="font-mono font-semibold">[{testRes.status}]</span>{" "}
                    {testRes.message} {typeof testRes.tool_count === "number" ? `(${testRes.tool_count} tools)` : ""}
                    {Array.isArray(testRes.search_provider_order) && testRes.search_provider_order.length
                      ? ` | active providers: ${testRes.search_provider_order.join("→")}`
                      : ""}
                    {testRes.tested_at ? ` @ ${String(testRes.tested_at)}` : ""}
                  </div>
                )}
                {Array.isArray(testRes?.tools) && testRes.tools.length > 0 && (
                  <div className="text-[11px] text-slate-300">
                    tools: {testRes.tools.join(", ")}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <div className="space-y-1.5 border-t border-slate-800 pt-3">
          <div className="text-slate-300 font-semibold">MCP Env Key Status</div>
          {Object.entries(config.mcp_env_health || {}).map(([k, st]: [string, any]) => {
            const testRes = mcpEnvTestResults[k];
            const isTesting = testingMcpEnv === k;
            return (
              <div key={k} className="rounded-lg bg-slate-950/70 px-3 py-2 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-white font-mono">{k} <span className="text-slate-400">[{st.key_source}]</span></div>
                  <div className="flex items-center gap-2">
                    <span className={`rounded px-2 py-0.5 font-semibold ${st.key_status === "SET" ? "bg-emerald-950 text-emerald-300" : st.key_status === "LOCKED" ? "bg-rose-950 text-rose-300" : "bg-amber-950 text-amber-300"}`}>
                      {st.key_status}
                    </span>
                    <button
                      type="button"
                      disabled={busy || isTesting}
                      onClick={async () => {
                        setTestingMcpEnv(k);
                        try {
                          const res = await onTestMcpEnvKey(k);
                          if (res) setMcpEnvTestResults((prev) => ({ ...prev, [k]: res }));
                        } finally {
                          setTestingMcpEnv(null);
                        }
                      }}
                      className="inline-flex items-center gap-1 rounded border border-violet-700/70 bg-violet-950/70 px-2 py-0.5 text-[11px] text-violet-200 hover:bg-violet-900/70 disabled:opacity-50"
                    >
                      {isTesting ? <Loader2 className="h-3 w-3 animate-spin" /> : "Test"}
                    </button>
                    <button
                      type="button"
                      disabled={busy || isTesting || vaultStatus.locked}
                      onClick={() => onDeleteMcpEnvKey(k)}
                      className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400 disabled:opacity-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
                {testRes && (
                  <div className={`rounded px-2 py-1 text-[11px] ${testRes.ok ? "bg-emerald-950/60 text-emerald-300" : "bg-amber-950/60 text-amber-300"}`}>
                    <span className="font-mono font-semibold">[{testRes.status}]</span> {testRes.message}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Google Drive & Sheets Connection (CLI / Standalone OAuth API) */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Globe className="h-4 w-4 text-emerald-400" /> Google Drive &amp; Sheets Connection
            </h3>
            <p className="mt-1 text-slate-400">
              Uses Antigravity shims inside the agent when present, or direct Drive v3 / Sheets v4 OAuth Desktop
              tokens stored AES-256-GCM encrypted in your vault when running outside the sandbox.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded px-2 py-0.5 font-semibold ${
                googleOAuth.connected
                  ? "bg-emerald-950 text-emerald-300"
                  : googleOAuth.cli_available
                    ? "bg-sky-950 text-sky-300"
                    : "bg-amber-950 text-amber-300"
              }`}
            >
              {googleOAuth.connected
                ? `OAUTH CONNECTED${googleOAuth.email ? ` (${googleOAuth.email})` : ""}`
                : googleOAuth.cli_available
                  ? "CLI SHIMS ACTIVE"
                  : "OAUTH SETUP NEEDED"}
            </span>
            <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
              active={googleOAuth.resolved_backend}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-slate-400">Backend Mode:</span>
          <SegmentedToggle
            options={[
              { value: "auto", label: "auto" },
              { value: "api", label: "api" },
              { value: "cli", label: "cli" },
            ]}
            value={googleOAuth.configured_backend as "auto" | "api" | "cli"}
            onChange={onSetGoogleBackend}
            disabled={busy}
          />
          <span className="text-[11px] text-slate-500">
            (auto = CLI if on PATH, else encrypted OAuth REST API)
          </span>
        </div>

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">Paste Google OAuth Desktop JSON (or pick file)</span>
              <label className="cursor-pointer rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] text-slate-200 hover:bg-slate-700">
                Load JSON File
                <input
                  type="file"
                  accept=".json,application/json"
                  className="hidden"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (file) setGoogleJsonText(await file.text());
                  }}
                />
              </label>
            </div>
            <textarea
              rows={3}
              value={googleJsonText}
              onChange={(e) => setGoogleJsonText(e.target.value)}
              placeholder='{"installed":{"client_id":"...apps.googleusercontent.com","client_secret":"..."}}'
              className="w-full rounded-lg border border-slate-700 bg-slate-950 p-2 font-mono text-[11px] text-white"
            />
          </div>
          <div className="space-y-2">
            <label className="block space-y-1">
              <span className="text-slate-400">Or enter Client ID</span>
              <input
                type="text"
                value={googleClientId}
                onChange={(e) => setGoogleClientId(e.target.value)}
                placeholder={googleOAuth.client_id_masked || "123456-abc.apps.googleusercontent.com"}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 font-mono text-white"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-slate-400">Client Secret</span>
              <input
                type="password"
                value={googleClientSecret}
                onChange={(e) => setGoogleClientSecret(e.target.value)}
                placeholder="GOCSPX-..."
                autoComplete="new-password"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 font-mono text-white"
              />
            </label>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={
              busy ||
              googleConnecting ||
              !vaultStatus.initialized ||
              vaultStatus.locked ||
              (!googleOAuth.client_configured &&
                !googleJsonText.trim() &&
                (!googleClientId.trim() || !googleClientSecret.trim()))
            }
            onClick={async () => {
              setGoogleConnecting(true);
              setGoogleFlowMsg("Opening Google consent window...");
              try {
                const res = await onStartGoogleOAuth({
                  raw_json: googleJsonText.trim() || undefined,
                  client_id: googleClientId.trim() || undefined,
                  client_secret: googleClientSecret.trim() || undefined,
                });
                setGoogleJsonText("");
                setGoogleClientSecret("");
                if (res?.auth_url) {
                  window.open(res.auth_url, "_blank", "noopener,noreferrer");
                  setGoogleFlowMsg("Waiting for Google sign-in callback on 127.0.0.1...");
                  const st = await pollUntil(
                    () => fetch("/api/google-oauth/status").then((r) => r.json()),
                    (data) => Boolean(data?.google_oauth_status && !data.google_oauth_status.flow_pending),
                    { intervalMs: 2000, maxAttempts: 60 }
                  );
                  const gs = st?.google_oauth_status;
                  if (gs && !gs.flow_pending) {
                    if (gs.flow_error) {
                      setGoogleFlowMsg(`OAuth error: ${gs.flow_error}`);
                    } else if (gs.connected) {
                      setGoogleFlowMsg(`Connected ${gs.email || "Google account"} (encrypted in vault).`);
                    }
                    await onRefreshConfig();
                  } else {
                    setGoogleFlowMsg("Timed out waiting for callback; retry or run CLI google-auth.");
                  }
                }
              } catch (err: any) {
                setGoogleFlowMsg(err?.message || "Failed to start OAuth.");
              } finally {
                setGoogleConnecting(false);
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {googleConnecting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <LogIn className="h-3.5 w-3.5" />}
            {googleOAuth.connected ? "Reconnect Google Account" : "Connect Google Account"}
          </button>
          {googleOAuth.client_configured && (
            <button
              type="button"
              disabled={busy || vaultStatus.locked}
              onClick={onDisconnectGoogleOAuth}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-700/70 bg-rose-950/60 px-3 py-2 font-semibold text-rose-200 hover:bg-rose-900/70 disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" /> Disconnect
            </button>
          )}
          {!vaultStatus.initialized && (
            <span className="text-amber-300">Initialize the Credential Vault above first to encrypt tokens.</span>
          )}
          {vaultStatus.locked && (
            <span className="text-rose-300">Unlock the Credential Vault above first.</span>
          )}
        </div>

        {googleFlowMsg && (
          <div className="rounded bg-slate-950 px-3 py-2 font-mono text-[11px] text-slate-200">
            {googleFlowMsg}
          </div>
        )}

        <details className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-[11px] text-slate-300">
          <summary className="cursor-pointer font-semibold text-slate-200">
            First-time setup: How to get Google Cloud OAuth Desktop JSON (5 mins, free)
          </summary>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-slate-400">
            <li>Open Google Cloud Console → create a project (e.g. <code>agentic-job-ops</code>).</li>
            <li>APIs &amp; Services → Library → enable <b>Google Drive API</b> and <b>Google Sheets API</b>.</li>
            <li>Google Auth Platform / OAuth consent screen → choose <b>External</b> → add your Gmail under <b>Test users</b>.</li>
            <li>Clients → <b>Create OAuth client ID</b> → Application type: <b>Desktop app</b> → download JSON.</li>
            <li>Load or paste that JSON above and click <b>Connect Google Account</b> (or run <code>job-ops google-auth --client-secret-file ...</code>).</li>
          </ol>
        </details>
      </div>

      {/* Thresholds & Budget Editor */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-5">
        <h3 className="text-sm font-semibold text-white">Review Gate, Budget & Token Management</h3>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-4 text-xs">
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
          <label className="flex items-center gap-2 pt-5">
            <input
              type="checkbox"
              checked={atsDirectOnlyDiscovery}
              onChange={(e) => setAtsDirectOnlyDiscovery(e.target.checked)}
            />
            <span className="text-slate-300">ATS/Direct-only Discovery</span>
          </label>
        </div>

        <div className="grid grid-cols-1 gap-4 border-t border-slate-800 pt-4 sm:grid-cols-3 lg:grid-cols-6 text-xs">
          <label className="flex items-center gap-2 pt-4">
            <input
              type="checkbox"
              checked={budgetEnabled}
              onChange={(e) => setBudgetEnabled(e.target.checked)}
            />
            <span className="text-slate-300">Enforce Budget</span>
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Daily USD Cap ($)</span>
            <input
              type="number"
              step="0.5"
              min={0}
              value={dailyCap}
              onChange={(e) => setDailyCap(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Monthly USD Cap ($)</span>
            <input
              type="number"
              step="1"
              min={0}
              value={monthlyCap}
              onChange={(e) => setMonthlyCap(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Max Tokens / Job</span>
            <input
              type="number"
              step="1000"
              min={1000}
              value={maxJobTokens}
              onChange={(e) => setMaxJobTokens(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-400">Soft Downgrade (%)</span>
            <input
              type="number"
              min={10}
              max={100}
              value={softPct}
              onChange={(e) => setSoftPct(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
            />
          </label>
          <label className="flex items-center gap-2 pt-4">
            <input type="checkbox" checked={hardStop} onChange={(e) => setHardStop(e.target.checked)} />
            <span className="text-slate-300">Hard Stop at 100%</span>
          </label>
        </div>

        <button
          onClick={() =>
            onSaveThresholds({
              review_threshold: threshold,
              max_review_loops: maxLoops,
              dry_run: dryRun,
              ats_direct_only_discovery: atsDirectOnlyDiscovery,
              budget_enabled: budgetEnabled,
              daily_usd_cap: dailyCap,
              monthly_usd_cap: monthlyCap,
              max_tokens_per_job: maxJobTokens,
              soft_downgrade_pct: Math.min(1, Math.max(0.1, softPct / 100)),
              hard_stop_at_cap: hardStop,
            })
          }
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
        >
          <Save className="h-3.5 w-3.5" /> Save Controls to config.yaml
        </button>
      </div>

      {/* AI Provider API Keys Vault */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Cpu className="h-4 w-4 text-sky-400" /> AI Model Provider API Keys Vault
            </h3>
            <p className="mt-1 text-slate-400">
              Shared dual-slot AES-256-GCM vault (<code>{vaultStatus.vault_file}</code>, <code>chmod 600</code>): decrypted
              lazily only at LLM request or verification time. Shell env vars override vault; local <code>.env</code> keys
              auto-migrate into the vault on setup/unlock.
            </p>
          </div>
          <VaultStatusBadge vaultStatus={vaultStatus} />
        </div>

        <VaultControlPanel
          vaultStatus={vaultStatus}
          busy={busy}
          rememberInKeyring={rememberInKeyring}
          onChangeRememberInKeyring={setRememberInKeyring}
          onSetupVault={onSetupVault}
          onUnlockVault={onUnlockVault}
          onLockVault={onLockVault}
          migrationSummary={migrationSummary}
        />

        <form onSubmit={handleProviderKeySubmit} className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="text-slate-400">Provider</span>
              <select
                value={keyProvider}
                onChange={(e) => setKeyProvider(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              >
                {keyedProviders.map(([name, info]: [string, any]) => (
                  <option key={name} value={name}>
                    {name} ({info.key_env})
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-slate-400">API Key</span>
              <input
                type="password"
                value={providerApiKey}
                onChange={(e) => setProviderApiKey(e.target.value)}
                placeholder="sk-... / AIza..."
                autoComplete="new-password"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="submit"
              disabled={busy || vaultStatus.locked || !providerApiKey.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-4 py-2 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" /> Save API Key
            </button>
            {vaultStatus.locked && (
              <span className="text-rose-300">Unlock the Encrypted Vault above to save or delete provider keys.</span>
            )}
            {!vaultStatus.initialized && (
              <span className="text-amber-300">
                Vault uninitialized — saving to local <code>.env</code> (<code>chmod 600</code>) until Master Passphrase is set.
              </span>
            )}
          </div>
        </form>

        <div className="grid grid-cols-1 gap-2 md:grid-cols-2 pt-1">
          {Object.entries(providerHealthMap)
            .filter(([name]) => name !== "mock")
            .map(([name, info]: [string, any]) => {
              const isLocked = info.key_status === "LOCKED";
              const keySet = info.key_status === "SET";
              const isTesting = testingProvider === name;
              const testRes = providerTestResults[name];
              return (
                <div key={name} className="rounded-lg bg-slate-950/70 px-3 py-2 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="truncate">
                      <span className="font-semibold text-white">{name}</span>
                      <span className="ml-2 text-slate-400">{info.key_env || "local"}</span>
                      {info.key_source && info.key_source !== "none" && (
                        <span
                          className={`ml-1.5 rounded px-1.5 py-0.5 font-mono text-[10px] ${
                            info.key_source === "encrypted_vault"
                              ? "bg-emerald-950/70 text-emerald-300"
                              : info.key_source === "encrypted_vault_locked"
                                ? "bg-rose-950/70 text-rose-300"
                                : info.key_source === "shell_env"
                                  ? "bg-amber-950/70 text-amber-300"
                                  : "bg-slate-800 text-slate-400"
                          }`}
                        >
                          [{info.key_source}]
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span
                        className={`rounded px-2 py-0.5 font-mono text-[11px] font-semibold ${
                          isLocked
                            ? "bg-rose-950 text-rose-300"
                            : keySet
                              ? "bg-emerald-950 text-emerald-300"
                              : info.key_status === "NOT_REQUIRED"
                                ? "bg-slate-800 text-slate-300"
                                : "bg-amber-950 text-amber-300"
                        }`}
                      >
                        {info.key_status}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 font-semibold ${
                          info.ready ? "bg-emerald-950 text-emerald-300" : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {info.ready ? "READY" : "OFFLINE"}
                      </span>
                      <button
                        type="button"
                        disabled={busy || isTesting}
                        onClick={async () => {
                          setTestingProvider(name);
                          try {
                            const res = await onTestProviderKey(name);
                            if (res) {
                              setProviderTestResults((prev) => ({ ...prev, [name]: res }));
                            }
                          } finally {
                            setTestingProvider(null);
                          }
                        }}
                        className="inline-flex items-center gap-1 rounded border border-sky-700/70 bg-sky-950/70 px-2 py-0.5 text-[11px] text-sky-200 hover:bg-sky-900/70 disabled:opacity-50"
                      >
                        {isTesting ? <Loader2 className="h-3 w-3 animate-spin" /> : "Verify"}
                      </button>
                      {(keySet || isLocked) &&
                        info.key_source !== "shell_env" &&
                        info.key_source !== "hermes_env" && (
                        <button
                          type="button"
                          onClick={() => onDeleteProviderKey(name)}
                          disabled={busy || isTesting || vaultStatus.locked}
                          title={`Clear ${name} API key from vault and .env`}
                          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400 disabled:opacity-40"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                  {testRes && (
                    <div
                      className={`rounded px-2 py-1 text-[11px] ${
                        testRes.ok ? "bg-emerald-950/60 text-emerald-300" : "bg-amber-950/60 text-amber-300"
                      }`}
                    >
                      <span className="font-mono font-semibold">[{testRes.status}]</span> {testRes.message}
                    </div>
                  )}
                </div>
              );
            })}
        </div>
      </div>

      {/* Tier & Per-Stage Model Routing */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-3">
        <h3 className="text-sm font-semibold text-white">Tier & Per-Stage Model Routing</h3>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {Object.entries(config.tiers || {}).map(([tier, tcfg]: [string, any]) => (
            <div key={tier} className="rounded-lg bg-slate-950/70 p-3">
              <div className="font-semibold uppercase text-indigo-400">{tier}</div>
              <div className="mt-1 text-white">Primary: {tcfg.primary}</div>
              <div className="mt-1 text-slate-400">Fallbacks: {(tcfg.fallback_chain || []).join(" → ")}</div>
            </div>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {Object.entries(config.steps || {}).map(([step, scfg]: [string, any]) => (
            <div key={step} className="rounded-lg bg-slate-950/70 p-2.5">
              <div className="font-mono font-semibold text-white">{step}</div>
              <div className="text-slate-400">Tier: {scfg.tier}</div>
              <div className="truncate text-sky-300">{scfg.primary || "(tier default)"}</div>
              <div className="text-[11px] text-slate-500">max_tokens: {scfg.max_tokens}</div>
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
