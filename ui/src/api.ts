export interface JobRecord {
  id: number;
  dedup_key: string;
  portal: string;
  url: string;
  title: string;
  company: string;
  location: string;
  work_mode: string;
  salary: string;
  posted_date: string;
  discovery_date?: string;
  expiry_date?: string;
  days_to_expiry?: number | null;
  applied_date?: string;
  days_since_applied?: number | null;
  channel_category?: string;
  jd_text: string;
  verification_status: string;
  discovery_source?: string;
  mcp_run?: {
    tool?: string;
    status?: string;
    latency_ms?: number;
    message?: string;
    mode?: string;
  };
  fit_score: number;
  fit_breakdown: Record<string, number>;
  watchouts: string[];
  ats_collision_flag: boolean;
  ats_notes: string;
  verdict: string;
  status: string;
  archetype: string;
  cv_path: string;
  cover_letter_path: string;
  audit_notes_path: string;
  drive_folder_url: string;
  drive_cv_url: string;
  drive_cl_url: string;
  tracker_synced: boolean;
  created_at: string;
  updated_at: string;
}

export interface ReviewLoop {
  id: number;
  job_id: number;
  loop_number: number;
  score: number;
  passed: boolean;
  dimensions: Record<string, number>;
  findings: string[];
  advisor_escalated: boolean;
  advisor_notes: string;
  audit_notes_md: string;
  created_at: string;
}

export interface StepRunRecord {
  id: number;
  job_id: number | null;
  step: string;
  status: string;
  summary: string;
  created_at: string;
  company: string | null;
  title: string | null;
}

export interface BatchRunItem {
  id: number;
  batch_id: number;
  job_id: number;
  company: string;
  title: string;
  archetype: string;
  state: "queued" | "generating" | "reviewing" | "syncing" | "passed" | "review_failed" | "budget_stopped" | "halted" | "failed";
  stage_detail: string;
  score: number | null;
  passed: boolean | null;
  synced: boolean;
  error: string;
  updated_at: string;
}

export interface BatchRunSnapshot {
  id: number | null;
  stages?: "generate_and_review" | "generate_only" | "review_only";
  auto_revise?: boolean;
  audit_only?: boolean;
  auto_sync?: boolean;
  status: "idle" | "queued" | "running" | "completed" | "cancelled" | "halted_budget" | "failed";
  cancel_requested?: boolean;
  created_at?: string;
  updated_at?: string;
  items: BatchRunItem[];
}

export interface BulkPhaseBPayload {
  job_ids: number[];
  stages: "generate_and_review" | "generate_only" | "review_only";
  auto_revise: boolean;
  audit_only: boolean;
  auto_sync: boolean;
  archetype_overrides?: Record<number, string>;
  force_regenerate?: boolean;
}

export async function pollUntil<T>(
  fn: () => Promise<T>,
  isDone: (result: T) => boolean,
  opts: { intervalMs?: number; maxAttempts?: number; signal?: AbortSignal; onTick?: (result: T) => void } = {}
): Promise<T | null> {
  const intervalMs = opts.intervalMs ?? 2000;
  const maxAttempts = opts.maxAttempts ?? 300;
  for (let i = 0; i < maxAttempts; i++) {
    if (opts.signal?.aborted) return null;
    await new Promise((r) => setTimeout(r, intervalMs));
    if (opts.signal?.aborted) return null;
    const res = await fn();
    opts.onTick?.(res);
    if (isDone(res)) return res;
  }
  return null;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(body || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getDashboard: () => req<any>("/api/dashboard"),
  getBudget: (jobId?: number) => req<any>(jobId ? `/api/budget?job_id=${jobId}` : "/api/budget"),
  getTelemetry: (params?: { step?: string; provider?: string; event?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.step) qs.set("step", params.step);
    if (params?.provider) qs.set("provider", params.provider);
    if (params?.event) qs.set("event", params.event);
    if (params?.limit) qs.set("limit", String(params.limit));
    const q = qs.toString();
    return req<any>(q ? `/api/telemetry?${q}` : "/api/telemetry");
  },
  getActivity: (limit = 10) => req<{ step_runs: StepRunRecord[] }>(`/api/activity?limit=${limit}`),
  getJobs: (status?: string) => req<{ jobs: JobRecord[] }>(status ? `/api/jobs?status=${status}` : "/api/jobs"),
  getJobDetail: (id: number) => req<any>(`/api/jobs/${id}`),
  discover: (payload: Record<string, unknown>) =>
    req<any>("/api/jobs/discover", { method: "POST", body: JSON.stringify(payload) }),
  discoverBatch: (raw_findings: string, log_to_reports = false) =>
    req<any>("/api/jobs/discover-batch", {
      method: "POST",
      body: JSON.stringify({ raw_findings, log_to_reports }),
    }),
  logReports: (job_ids?: number[], limit = 25) =>
    req<any>("/api/jobs/log-reports", {
      method: "POST",
      body: JSON.stringify({ job_ids, limit }),
    }),
  dailyScan: (payload: Record<string, unknown> = {}) =>
    req<any>("/api/pipeline/daily-scan", { method: "POST", body: JSON.stringify(payload) }),
  fetchJobJd: (id: number) => req<any>(`/api/jobs/${id}/fetch-jd`, { method: "POST" }),
  runFull: (payload: Record<string, unknown>) =>
    req<any>("/api/pipeline/run-full", { method: "POST", body: JSON.stringify(payload) }),
  startBulkPhaseB: (payload: BulkPhaseBPayload) =>
    req<BatchRunSnapshot>("/api/pipeline/bulk-phase-b", { method: "POST", body: JSON.stringify(payload) }),
  getBulkPhaseB: (batchId: number) => req<BatchRunSnapshot>(`/api/pipeline/bulk-phase-b/${batchId}`),
  getLatestBulkPhaseB: () => req<BatchRunSnapshot>("/api/pipeline/bulk-phase-b/latest"),
  cancelBulkPhaseB: (batchId: number) =>
    req<BatchRunSnapshot>(`/api/pipeline/bulk-phase-b/${batchId}/cancel`, { method: "POST" }),
  decision: (id: number, action: "approve" | "hold" | "discard" | "mark_applied") =>
    req<any>(`/api/jobs/${id}/decision`, { method: "POST", body: JSON.stringify({ action }) }),
  generate: (id: number, archetype?: string) =>
    req<any>(`/api/jobs/${id}/generate`, { method: "POST", body: JSON.stringify({ archetype }) }),
  fetchDriveDocs: (id: number) => req<any>(`/api/jobs/${id}/fetch-drive-docs`, { method: "POST" }),
  review: (id: number, auto_revise = true, audit_only = false) =>
    req<any>(`/api/jobs/${id}/review`, {
      method: "POST",
      body: JSON.stringify({ auto_revise, audit_only }),
    }),
  sync: (id: number) => req<any>(`/api/jobs/${id}/sync`, { method: "POST" }),
  pullFromDrive: () => req<any>("/api/sync/pull", { method: "POST" }),
  prefill: (id: number) => req<any>(`/api/jobs/${id}/prefill`, { method: "POST" }),
  getConfig: () => req<any>("/api/config"),
  updateThresholds: (payload: Record<string, unknown>) =>
    req<any>("/api/config/thresholds", { method: "PUT", body: JSON.stringify(payload) }),
  saveCredentials: (
    portal: string,
    email: string,
    password: string,
    passphrase?: string,
    remember_in_keyring = true
  ) =>
    req<any>("/api/credentials", {
      method: "PUT",
      body: JSON.stringify({ portal, email, password, passphrase: passphrase || undefined, remember_in_keyring }),
    }),
  getVaultStatus: () => req<any>("/api/vault/status"),
  setupVault: (passphrase: string, current_passphrase?: string, remember_in_keyring = true) =>
    req<any>("/api/vault/setup", {
      method: "POST",
      body: JSON.stringify({
        passphrase,
        current_passphrase: current_passphrase || undefined,
        remember_in_keyring,
      }),
    }),
  unlockVault: (passphrase: string, remember_in_keyring = true) =>
    req<any>("/api/vault/unlock", {
      method: "POST",
      body: JSON.stringify({ passphrase, remember_in_keyring }),
    }),
  lockVault: (clear_keyring_slot = false) =>
    req<any>("/api/vault/lock", {
      method: "POST",
      body: JSON.stringify({ clear_keyring_slot }),
    }),
  testCredentials: (portal: string) =>
    req<any>(`/api/credentials/${encodeURIComponent(portal)}/test`, { method: "POST" }),
  deleteCredentials: (portal: string) =>
    req<any>(`/api/credentials/${encodeURIComponent(portal)}`, { method: "DELETE" }),
  saveProviderKey: (provider: string, api_key: string, passphrase?: string, remember_in_keyring = true) =>
    req<any>("/api/providers/keys", {
      method: "PUT",
      body: JSON.stringify({
        provider,
        api_key,
        passphrase: passphrase || undefined,
        remember_in_keyring,
      }),
    }),
  deleteProviderKey: (provider: string) =>
    req<any>(`/api/providers/keys/${encodeURIComponent(provider)}`, { method: "DELETE" }),
  testProviderKey: (provider: string) =>
    req<any>(`/api/providers/${encodeURIComponent(provider)}/test`, { method: "POST" }),
  upsertPortal: (payload: Record<string, unknown>) =>
    req<any>("/api/portals", { method: "POST", body: JSON.stringify(payload) }),
  deletePortal: (portal: string) =>
    req<any>(`/api/portals/${encodeURIComponent(portal)}`, { method: "DELETE" }),
  upsertMcpServer: (payload: Record<string, unknown>) =>
    req<any>("/api/mcp-servers", { method: "POST", body: JSON.stringify(payload) }),
  deleteMcpServer: (serverId: string) =>
    req<any>(`/api/mcp-servers/${encodeURIComponent(serverId)}`, { method: "DELETE" }),
  testMcpServer: (serverId: string) =>
    req<any>(`/api/mcp-servers/${encodeURIComponent(serverId)}/test`, { method: "POST" }),
  saveMcpEnvKey: (key: string, value: string, passphrase?: string, remember_in_keyring = true) =>
    req<any>("/api/mcp-env-keys", {
      method: "PUT",
      body: JSON.stringify({ key, value, passphrase: passphrase || undefined, remember_in_keyring }),
    }),
  deleteMcpEnvKey: (key: string) =>
    req<any>(`/api/mcp-env-keys/${encodeURIComponent(key)}`, { method: "DELETE" }),
  testMcpEnvKey: (key: string) =>
    req<any>(`/api/mcp-env-keys/${encodeURIComponent(key)}/test`, { method: "POST" }),
  getGoogleOAuthStatus: () => req<{ google_oauth_status: any }>("/api/google-oauth/status"),
  setGoogleBackend: (backend: "auto" | "cli" | "api") =>
    req<any>("/api/google-oauth/backend", { method: "PUT", body: JSON.stringify({ backend }) }),
  startGoogleOAuth: (payload: { raw_json?: string; client_id?: string; client_secret?: string }) =>
    req<any>("/api/google-oauth/start", { method: "POST", body: JSON.stringify(payload) }),
  disconnectGoogleOAuth: () => req<any>("/api/google-oauth/disconnect", { method: "POST" }),
  getPermissions: () => req<{ matrix: any[] }>("/api/permissions"),
};
