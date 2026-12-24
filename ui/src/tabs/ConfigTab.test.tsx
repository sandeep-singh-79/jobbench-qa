import type { ComponentProps } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ConfigTab } from "./ConfigTab";

const baseConfig = {
  app: { dry_run: false },
  review_gate: { review_threshold: 7, max_review_loops: 2 },
  budget: {
    enabled: true,
    daily_usd_cap: 5,
    monthly_usd_cap: 50,
    max_tokens_per_job: 40000,
    soft_downgrade_pct: 0.8,
    hard_stop_at_cap: true,
  },
  portals: {},
  portal_credentials_status: {},
  provider_health: {},
  google_oauth_status: { configured_backend: "auto" },
  vault_status: { initialized: false, locked: false, vault_file: "config/credentials.local.enc" },
  mcp_servers: {},
  mcp_test_cache: {},
  mcp_env_health: {},
};

function renderConfigTab(overrides: Partial<ComponentProps<typeof ConfigTab>> = {}) {
  const props: ComponentProps<typeof ConfigTab> = {
    config: baseConfig,
    permissions: [],
    busy: false,
    onSaveThresholds: vi.fn(async () => {}),
    onSaveCredentials: vi.fn(async () => {}),
    onSetupVault: vi.fn(async () => {}),
    onUnlockVault: vi.fn(async () => {}),
    onLockVault: vi.fn(async () => {}),
    onTestCredentials: vi.fn(async () => ({})),
    onDeleteCredentials: vi.fn(async () => {}),
    onSaveProviderKey: vi.fn(async () => {}),
    onDeleteProviderKey: vi.fn(async () => {}),
    onTestProviderKey: vi.fn(async () => ({})),
    onUpsertPortal: vi.fn(async () => {}),
    onDeletePortal: vi.fn(async () => {}),
    onUpsertMcpServer: vi.fn(async () => true),
    onDeleteMcpServer: vi.fn(async () => {}),
    onTestMcpServer: vi.fn(async () => ({})),
    onSaveMcpEnvKey: vi.fn(async () => {}),
    onDeleteMcpEnvKey: vi.fn(async () => {}),
    onTestMcpEnvKey: vi.fn(async () => ({})),
    onSetGoogleBackend: vi.fn(async () => {}),
    onStartGoogleOAuth: vi.fn(async () => ({})),
    onDisconnectGoogleOAuth: vi.fn(async () => {}),
    onRefreshConfig: vi.fn(async () => {}),
    ...overrides,
  };
  render(<ConfigTab {...props} />);
  return props;
}

function mcpSection() {
  const heading = screen.getByRole("heading", { name: /MCP Discovery Servers/i });
  return heading.closest("div")?.parentElement?.parentElement as HTMLElement;
}

describe("ConfigTab MCP policies", () => {
  it("prefills edit form and submits with replace_existing", async () => {
    const user = userEvent.setup();
    const onUpsertMcpServer = vi.fn(async () => true);
    renderConfigTab({
      config: {
        ...baseConfig,
        mcp_servers: {
          briansjobsearch_test: {
            enabled: true,
            transport: "stdio",
            command: "npx",
            args: ["-y", "briansjobsearch-mcp"],
            cwd: "",
            env_refs: ["TAVILY_API_KEY"],
            allowed_roles: ["job-discovery-triage"],
            allowed_phases: ["discover"],
            allowed_tools: ["plan_search", "find_jobs"],
            timeout_seconds: 10,
            max_output_bytes: 200000,
            search_provider_order: ["tavily", "firecrawl", "serpapi"],
            failover_on_empty_results: false,
            firecrawl_max_limit: 10,
            require_searxng_json: true,
          },
        },
      },
      onUpsertMcpServer,
    });

    const section = mcpSection();
    await user.click(within(section).getByRole("button", { name: "Edit" }));
    expect(within(section).getByDisplayValue("briansjobsearch_test")).toBeInTheDocument();

    const saveBtn = within(section).getByRole("button", { name: /Save MCP Server Changes/i });
    expect(saveBtn).toBeEnabled();
    fireEvent.submit(saveBtn.closest("form") as HTMLFormElement);
    await waitFor(() => expect(onUpsertMcpServer).toHaveBeenCalledTimes(1));
    const firstCall = (onUpsertMcpServer.mock.calls as unknown as Array<Array<unknown>>)[0];
    expect(firstCall).toBeDefined();
    const payload = (firstCall?.[0] ?? {}) as Record<string, unknown>;
    expect(payload.replace_existing).toBe(true);
    expect(payload.id).toBe("briansjobsearch_test");
  });

  it("retains MCP form values when save fails", async () => {
    const user = userEvent.setup();
    const onUpsertMcpServer = vi.fn(async () => false);
    renderConfigTab({ onUpsertMcpServer });
    const section = mcpSection();

    await user.type(within(section).getByPlaceholderText("briansjobsearch"), "my-server");
    await user.clear(within(section).getByPlaceholderText("npx"));
    await user.type(within(section).getByPlaceholderText("npx"), "npx");
    const addBtn = within(section).getByRole("button", { name: /Add MCP Server/i });
    expect(addBtn).toBeEnabled();
    fireEvent.submit(addBtn.closest("form") as HTMLFormElement);

    await waitFor(() => expect(onUpsertMcpServer).toHaveBeenCalledTimes(1));
    expect(within(section).getByDisplayValue("my-server")).toBeInTheDocument();
    expect(within(section).getByDisplayValue("npx")).toBeInTheDocument();
  });

  it("blocks submit when enabled with missing policy fields", async () => {
    const user = userEvent.setup();
    renderConfigTab();
    const section = mcpSection();

    await user.type(within(section).getByPlaceholderText("briansjobsearch"), "my-server");
    await user.clear(within(section).getByPlaceholderText("npx"));
    await user.type(within(section).getByPlaceholderText("npx"), "npx");
    await user.clear(within(section).getByPlaceholderText("job-discovery-triage"));

    expect(within(section).getByRole("button", { name: /Add MCP Server/i })).toBeDisabled();
  });

  it("honors delete confirmation", async () => {
    const user = userEvent.setup();
    const onDeleteMcpServer = vi.fn(async () => {});
    renderConfigTab({
      config: {
        ...baseConfig,
        mcp_servers: {
          briansjobsearch_test: {
            enabled: true,
            transport: "stdio",
            command: "npx",
            args: [],
            env_refs: [],
            allowed_roles: ["job-discovery-triage"],
            allowed_phases: ["discover"],
            allowed_tools: ["find_jobs"],
          },
        },
      },
      onDeleteMcpServer,
    });

    const deleteBtn = screen.getByTitle("Remove briansjobsearch_test");
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
    await user.click(deleteBtn);
    expect(onDeleteMcpServer).not.toHaveBeenCalled();

    confirmSpy.mockReturnValue(true);
    await user.click(deleteBtn);
    expect(onDeleteMcpServer).toHaveBeenCalledWith("briansjobsearch_test");
    confirmSpy.mockRestore();
  });
});

describe("ConfigTab ATS/direct-only controls", () => {
  it("submits ats_direct_only_discovery in thresholds payload", async () => {
    const user = userEvent.setup();
    const onSaveThresholds = vi.fn(async () => {});
    renderConfigTab({ onSaveThresholds });

    await user.click(screen.getByRole("checkbox", { name: /ATS\/Direct-only Discovery/i }));
    await user.click(screen.getByRole("button", { name: /Save Controls to config\.yaml/i }));

    await waitFor(() => expect(onSaveThresholds).toHaveBeenCalledTimes(1));
    const firstCall = (onSaveThresholds.mock.calls as unknown as Array<Array<unknown>>)[0];
    const payload = (firstCall?.[0] ?? {}) as Record<string, unknown>;
    expect(payload.ats_direct_only_discovery).toBe(true);
  });

  it("submits portal source_class in upsert payload", async () => {
    const user = userEvent.setup();
    const onUpsertPortal = vi.fn(async () => {});
    renderConfigTab({ onUpsertPortal });

    await user.type(screen.getByPlaceholderText("instahyre"), "custom-ats");
    await user.selectOptions(screen.getByLabelText("Source Class"), "direct_ats");
    await user.click(screen.getByRole("button", { name: /Add \/ Update Portal/i }));

    await waitFor(() => expect(onUpsertPortal).toHaveBeenCalledTimes(1));
    const firstCall = (onUpsertPortal.mock.calls as unknown as Array<Array<unknown>>)[0];
    const payload = (firstCall?.[0] ?? {}) as Record<string, unknown>;
    expect(payload.source_class).toBe("direct_ats");
  });
});
