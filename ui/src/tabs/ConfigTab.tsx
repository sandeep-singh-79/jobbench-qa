import React, { useEffect, useState } from "react";
import { Cpu, Globe, KeyRound, Loader2, Lock, LogIn, Plus, Save, Shield, Trash2, Unlock } from "lucide-react";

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
  onSaveProviderKey: (provider: string, apiKey: string) => Promise<void>;
  onDeleteProviderKey: (provider: string) => Promise<void>;
  onTestProviderKey: (provider: string) => Promise<any>;
  onUpsertPortal: (payload: Record<string, unknown>) => Promise<void>;
  onDeletePortal: (portal: string) => Promise<void>;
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
  onSetGoogleBackend,
  onStartGoogleOAuth,
  onDisconnectGoogleOAuth,
  onRefreshConfig,
  busy,
}) => {
  const [threshold, setThreshold] = useState(7.0);
  const [maxLoops, setMaxLoops] = useState(2);
  const [dryRun, setDryRun] = useState(false);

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
  const [vaultPassphrase, setVaultPassphrase] = useState("");
  const [vaultCurrentPassphrase, setVaultCurrentPassphrase] = useState("");
  const [rememberInKeyring, setRememberInKeyring] = useState(true);
  const [showRotateVault, setShowRotateVault] = useState(false);
  const [testingPortal, setTestingPortal] = useState<string | null>(null);
  const [credTestResults, setCredTestResults] = useState<Record<string, any>>({});

  // Local-only AI provider API key state (saved to gitignored .env, never browser storage)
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
  const [portalUrls, setPortalUrls] = useState("");
  const [portalRpm, setPortalRpm] = useState(12);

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
    vault_file: "config/credentials.local.enc",
  };
  const providerHealthMap = config.provider_health || {};
  const keyedProviders = Object.entries(providerHealthMap).filter(
    ([name, info]: [string, any]) => name !== "mock" && Boolean(info?.key_env)
  );

  const handleProviderKeySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!providerApiKey.trim()) return;
    await onSaveProviderKey(keyProvider, providerApiKey.trim());
    setProviderApiKey("");
  };

  const handleCredSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!credEmail.trim() || !credPassword) return;
    await onSaveCredentials(credPortal, credEmail.trim(), credPassword, undefined, rememberInKeyring);
    setCredEmail("");
    setCredPassword("");
  };

  const handleVaultSetupOrUnlock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vaultPassphrase) return;
    if (vaultStatus.locked) {
      await onUnlockVault(vaultPassphrase, rememberInKeyring);
    } else {
      await onSetupVault(vaultPassphrase, vaultCurrentPassphrase || undefined, rememberInKeyring);
    }
    setVaultPassphrase("");
    setVaultCurrentPassphrase("");
    setShowRotateVault(false);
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
            <span
              className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                vaultStatus.locked
                  ? "bg-rose-950 text-rose-300"
                  : vaultStatus.unlocked
                    ? "bg-emerald-950 text-emerald-300"
                    : "bg-amber-950 text-amber-300"
              }`}
            >
              {vaultStatus.locked
                ? "LOCKED"
                : vaultStatus.unlocked
                  ? "ENCRYPTED & UNLOCKED"
                  : "UNINITIALIZED"}
            </span>
          </div>

          {/* Vault Passphrase Setup / Unlock / Lock Panel */}
          <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-2.5">
            {(!vaultStatus.initialized || vaultStatus.locked || showRotateVault) && (
              <form onSubmit={handleVaultSetupOrUnlock} className="space-y-2.5">
                <div className="font-semibold text-slate-200 flex items-center gap-1.5">
                  {vaultStatus.locked ? (
                    <>
                      <Unlock className="h-3.5 w-3.5 text-amber-400" />
                      Unlock Encrypted Vault (enter Master Passphrase)
                    </>
                  ) : vaultStatus.initialized ? (
                    <>
                      <Lock className="h-3.5 w-3.5 text-sky-400" />
                      Rotate Master Passphrase
                    </>
                  ) : (
                    <>
                      <Lock className="h-3.5 w-3.5 text-emerald-400" />
                      Set Master Passphrase &amp; Encrypt Local Credentials
                      {vaultStatus.plaintext_legacy_count > 0 && (
                        <span className="text-amber-300 font-normal">
                          (auto-migrates {vaultStatus.plaintext_legacy_count} plaintext entry)
                        </span>
                      )}
                    </>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {showRotateVault && vaultStatus.locked && (
                    <input
                      type="password"
                      value={vaultCurrentPassphrase}
                      onChange={(e) => setVaultCurrentPassphrase(e.target.value)}
                      placeholder="Current passphrase"
                      autoComplete="current-password"
                      className="flex-1 min-w-[150px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
                    />
                  )}
                  <input
                    type="password"
                    value={vaultPassphrase}
                    onChange={(e) => setVaultPassphrase(e.target.value)}
                    placeholder={
                      vaultStatus.locked ? "Enter Master Passphrase" : "New Master Passphrase (min 8 chars)"
                    }
                    autoComplete="new-password"
                    className="flex-1 min-w-[180px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
                  />
                  <button
                    type="submit"
                    disabled={busy || (!vaultStatus.locked && vaultPassphrase.length < 8) || !vaultPassphrase}
                    className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                  >
                    {vaultStatus.locked ? "Unlock Vault" : vaultStatus.initialized ? "Update Passphrase" : "Encrypt & Initialize"}
                  </button>
                  {showRotateVault && (
                    <button
                      type="button"
                      onClick={() => {
                        setShowRotateVault(false);
                        setVaultPassphrase("");
                        setVaultCurrentPassphrase("");
                      }}
                      className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-slate-300 hover:bg-slate-800"
                    >
                      Cancel
                    </button>
                  )}
                </div>
                <label className="flex items-center gap-2 text-[11px] text-slate-400">
                  <input
                    type="checkbox"
                    checked={rememberInKeyring}
                    onChange={(e) => setRememberInKeyring(e.target.checked)}
                    className="accent-indigo-500"
                  />
                  Cache wrapped unlock key in OS Keychain ({vaultStatus.keyring_available ? "available" : "unavailable on this OS"})
                </label>
              </form>
            )}

            {vaultStatus.initialized && vaultStatus.unlocked && !showRotateVault && (
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <span className="text-slate-300">
                  OS Keychain slot:{" "}
                  <strong>{vaultStatus.keyring_slot_present ? "ACTIVE (zero-prompt unlock)" : "OFF (RAM-only passphrase)"}</strong>
                </span>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setShowRotateVault(true)}
                    className="rounded border border-slate-700 px-2 py-1 text-slate-200 hover:bg-slate-800"
                  >
                    Change Passphrase
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onLockVault(false)}
                    className="rounded border border-amber-700/70 bg-amber-950/50 px-2 py-1 text-amber-200 hover:bg-amber-900/60"
                  >
                    Lock Session
                  </button>
                  {vaultStatus.keyring_slot_present && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onLockVault(true)}
                      className="rounded border border-rose-700/70 bg-rose-950/50 px-2 py-1 text-rose-200 hover:bg-rose-900/60"
                    >
                      Clear Keychain Cache
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>

          <form onSubmit={handleCredSubmit} className="space-y-3">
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
          {(["auto", "api", "cli"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              disabled={busy}
              onClick={() => onSetGoogleBackend(mode)}
              className={`rounded-lg border px-3 py-1.5 font-mono text-[11px] font-semibold ${
                googleOAuth.configured_backend === mode
                  ? "border-emerald-500/60 bg-emerald-600/20 text-emerald-200"
                  : "border-slate-700 bg-slate-950 text-slate-300 hover:bg-slate-800"
              }`}
            >
              {mode}
            </button>
          ))}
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
                  let done = false;
                  for (let i = 0; i < 60; i++) {
                    await new Promise((r) => setTimeout(r, 2000));
                    const st = await fetch("/api/google-oauth/status").then((r) => r.json());
                    const gs = st?.google_oauth_status;
                    if (gs && !gs.flow_pending) {
                      done = true;
                      if (gs.flow_error) {
                        setGoogleFlowMsg(`OAuth error: ${gs.flow_error}`);
                      } else if (gs.connected) {
                        setGoogleFlowMsg(`Connected ${gs.email || "Google account"} (encrypted in vault).`);
                      }
                      await onRefreshConfig();
                      break;
                    }
                  }
                  if (!done) setGoogleFlowMsg("Timed out waiting for callback; retry or run CLI google-auth.");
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
      <form
        onSubmit={handleProviderKeySubmit}
        className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 text-xs space-y-4"
      >
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <Cpu className="h-4 w-4 text-sky-400" /> AI Model Provider API Keys Vault
          </h3>
          <p className="mt-1 text-slate-400">
            Saved locally to gitignored <code>.env</code> (<code>chmod 600</code>). Never committed or returned in API
            responses — only <code>SET</code> / <code>NOT SET</code> and readiness are exposed.
          </p>
        </div>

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

        <button
          type="submit"
          disabled={busy || !providerApiKey.trim()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-4 py-2 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" /> Save API Key to .env
        </button>

        <div className="grid grid-cols-1 gap-2 md:grid-cols-2 pt-1">
          {Object.entries(providerHealthMap)
            .filter(([name]) => name !== "mock")
            .map(([name, info]: [string, any]) => {
              const keySet = info.key_status === "SET";
              const isTesting = testingProvider === name;
              const testRes = providerTestResults[name];
              return (
                <div key={name} className="rounded-lg bg-slate-950/70 px-3 py-2 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="truncate">
                      <span className="font-semibold text-white">{name}</span>
                      <span className="ml-2 text-slate-400">{info.key_env || "local"}</span>
                      {info.key_source === "shell_env" && (
                        <span className="ml-1.5 rounded bg-amber-950/70 px-1.5 py-0.5 text-[10px] text-amber-300">
                          shell_env
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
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
                      {keySet && (
                        <button
                          type="button"
                          onClick={() => onDeleteProviderKey(name)}
                          disabled={busy || isTesting}
                          title={`Clear ${info.key_env} from .env`}
                          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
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
      </form>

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
