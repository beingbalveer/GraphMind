import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SettingsPage } from "../SettingsPage";
import type { LLMConfig } from "@/hooks/useModelConfig";
import { DEFAULT_PREFERENCES } from "@/lib/preferencesApi";
import type { WorkspaceItem } from "@/lib/workspaceApi";

const securityMocks = vi.hoisted(() => ({
  getSecurityStatus: vi.fn(),
  listAuditLog: vi.fn(),
  verifyAuditLog: vi.fn(),
  getCmekConfig: vi.fn(),
  updateCmekConfig: vi.fn(),
  rotateCmekKey: vi.fn(),
}));

vi.mock("@/lib/securityApi", () => securityMocks);

const config: LLMConfig = {
  provider: "gemini",
  model: "gemini-2.5-flash",
  temperature: 0.7,
  maxTokens: 4096,
  systemPrompt: "",
  geminiApiKey: "",
  openaiApiKey: "",
  anthropicApiKey: "",
  deepseekApiKey: "",
  ollamaBaseUrl: "http://localhost:11434",
};

const workspace: WorkspaceItem = {
  id: "ws-security",
  name: "Secure Lab",
  description: "Compliance workspace",
  viewportX: 0,
  viewportY: 0,
  zoom: 1,
  nodeCount: 3,
  createdAt: "2026-12-15T00:00:00Z",
  updatedAt: "2026-12-15T00:00:00Z",
};

function auditEntry(index: number) {
  return {
    id: `aud-${index}`,
    sequence: index,
    workspaceId: workspace.id,
    actorId: "usr-owner",
    action: "node.created",
    targetType: "node",
    targetId: `node-${index}`,
    summary: `Entry ${index}`,
    metadata: {},
    createdAt: "2026-12-15T09:00:00Z",
  };
}

const unavailableCmek = {
  enabled: false,
  provider: null,
  keyId: null,
  currentKeyVersion: null,
  available: false,
  availableProviders: [],
  keys: [],
  updatedAt: null,
};

const availableCmek = {
  enabled: false,
  provider: null,
  keyId: null,
  currentKeyVersion: null,
  available: true,
  availableProviders: ["local"],
  keys: [],
  updatedAt: null,
};

function renderSettings(currentWorkspace: WorkspaceItem | null = workspace) {
  render(
    <SettingsPage
      config={config}
      onSaveConfig={vi.fn()}
      onResetDefaults={vi.fn()}
      onNavigateBack={vi.fn()}
      preferences={DEFAULT_PREFERENCES}
      onSavePreferences={vi.fn()}
      currentWorkspace={currentWorkspace}
    />,
  );
}

async function openSecurityTab() {
  const tab = await screen.findByRole("tab", { name: "Security" });
  const user = userEvent.setup();
  await user.click(tab);
  return user;
}

beforeEach(() => {
  vi.clearAllMocks();
  securityMocks.getSecurityStatus.mockResolvedValue({
    canManage: true,
    cmekAvailable: true,
    cmekEnabled: false,
  });
  securityMocks.listAuditLog.mockImplementation(async (_workspaceId: string, filters: { offset?: number }) => {
    const offset = filters?.offset ?? 0;
    const count = Math.max(0, Math.min(10, 25 - offset));
    return {
      entries: Array.from({ length: count }, (_, i) => auditEntry(offset + i + 1)),
      total: 25,
      limit: 10,
      offset,
    };
  });
  securityMocks.verifyAuditLog.mockResolvedValue({
    valid: true,
    entriesChecked: 25,
    firstInvalidSequence: null,
  });
  securityMocks.getCmekConfig.mockResolvedValue(unavailableCmek);
  securityMocks.updateCmekConfig.mockResolvedValue(unavailableCmek);
  securityMocks.rotateCmekKey.mockResolvedValue(unavailableCmek);
});

describe("BD-127 security settings", () => {
  it("shows the Security tab only for a workspace owner", async () => {
    securityMocks.getSecurityStatus.mockResolvedValue({
      canManage: false,
      cmekAvailable: true,
      cmekEnabled: false,
    });
    renderSettings(workspace);
    await waitFor(() =>
      expect(securityMocks.getSecurityStatus).toHaveBeenCalledWith(
        workspace.id,
        expect.any(AbortSignal),
      ),
    );
    expect(screen.queryByRole("tab", { name: "Security" })).not.toBeInTheDocument();
  });

  it("does not show the Security tab without a workspace in scope", () => {
    renderSettings(null);
    expect(securityMocks.getSecurityStatus).not.toHaveBeenCalled();
    expect(screen.queryByRole("tab", { name: "Security" })).not.toBeInTheDocument();
  });

  it("lists, filters, paginates, and verifies the audit log", async () => {
    renderSettings();
    const user = await openSecurityTab();

    expect(await screen.findByText("Entry 1")).toBeInTheDocument();
    expect(securityMocks.listAuditLog).toHaveBeenCalledWith(
      workspace.id,
      expect.objectContaining({ limit: 10, offset: 0 }),
    );
    expect(screen.getByText("Showing 1–10 of 25")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Entry 11")).toBeInTheDocument();
    expect(securityMocks.listAuditLog).toHaveBeenCalledWith(
      workspace.id,
      expect.objectContaining({ offset: 10 }),
    );

    await user.type(screen.getByLabelText("Filter by action"), "workspace.exported");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));
    await waitFor(() =>
      expect(securityMocks.listAuditLog).toHaveBeenLastCalledWith(
        workspace.id,
        expect.objectContaining({ action: "workspace.exported", offset: 0 }),
      ),
    );

    await user.click(screen.getByRole("button", { name: /Verify integrity/ }));
    expect(
      await screen.findByText("Audit chain verified: 25 entries checked."),
    ).toBeInTheDocument();
    expect(securityMocks.verifyAuditLog).toHaveBeenCalledWith(workspace.id);
  });

  it("reports a failed integrity check", async () => {
    securityMocks.verifyAuditLog.mockResolvedValue({
      valid: false,
      entriesChecked: 3,
      firstInvalidSequence: 3,
    });
    renderSettings();
    const user = await openSecurityTab();
    await user.click(await screen.findByRole("button", { name: /Verify integrity/ }));
    expect(
      await screen.findByText(/Audit chain verification failed at sequence 3/i),
    ).toBeInTheDocument();
  });

  it("explains unavailable CMEK instead of rendering dead controls", async () => {
    renderSettings();
    await openSecurityTab();
    expect(
      await screen.findByText(/Customer-managed encryption keys are not available/i),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("switch", { name: "Customer-managed encryption keys" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Rotate key/ })).not.toBeInTheDocument();
  });

  it("enables, rotates, and disables workspace CMEK with key-version metadata", async () => {
    const enabledCmek = {
      enabled: true,
      provider: "local",
      keyId: "local-master",
      currentKeyVersion: 1,
      available: true,
      availableProviders: ["local"],
      keys: [
        {
          keyVersion: 1,
          status: "active",
          provider: "local",
          keyId: "local-master",
          createdAt: "2026-12-15T09:00:00Z",
          retiredAt: null,
        },
      ],
      updatedAt: "2026-12-15T09:00:00Z",
    };
    const rotatedCmek = {
      ...enabledCmek,
      currentKeyVersion: 2,
      keys: [
        {
          ...enabledCmek.keys[0],
          status: "retired",
          retiredAt: "2026-12-15T09:05:00Z",
        },
        {
          keyVersion: 2,
          status: "active",
          provider: "local",
          keyId: "local-master",
          createdAt: "2026-12-15T09:05:00Z",
          retiredAt: null,
        },
      ],
    };
    securityMocks.getCmekConfig.mockResolvedValue(availableCmek);
    securityMocks.updateCmekConfig
      .mockResolvedValueOnce(enabledCmek)
      .mockResolvedValueOnce({ ...enabledCmek, enabled: false });
    securityMocks.rotateCmekKey.mockResolvedValue(rotatedCmek);

    renderSettings();
    const user = await openSecurityTab();
    const toggle = await screen.findByRole("switch", {
      name: "Customer-managed encryption keys",
    });

    await user.type(screen.getByLabelText("Key identifier"), "team-key");
    await user.click(toggle);
    await waitFor(() =>
      expect(securityMocks.updateCmekConfig).toHaveBeenCalledWith(workspace.id, {
        enabled: true,
        provider: "local",
        keyId: "team-key",
      }),
    );
    expect((await screen.findAllByText("v1")).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Active key version")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Rotate key/ }));
    await waitFor(() =>
      expect(securityMocks.rotateCmekKey).toHaveBeenCalledWith(workspace.id, {
        provider: "local",
        keyId: "local-master",
      }),
    );
    expect((await screen.findAllByText("v2")).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("retired")).toBeInTheDocument();

    const enabledToggle = screen.getByRole("switch", {
      name: "Customer-managed encryption keys",
    });
    await user.click(enabledToggle);
    await waitFor(() =>
      expect(securityMocks.updateCmekConfig).toHaveBeenLastCalledWith(workspace.id, {
        enabled: false,
        provider: "local",
        keyId: "local-master",
      }),
    );
  });
});
