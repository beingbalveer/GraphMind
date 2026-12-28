import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  AccessResponse,
  Member,
  SsoProvider,
} from "@/lib/accessApi";

const api = vi.hoisted(() => ({
  getAccess: vi.fn(),
  listMembers: vi.fn(),
  addMember: vi.fn(),
  updateMemberRole: vi.fn(),
  removeMember: vi.fn(),
  setBranchOverride: vi.fn(),
  deleteBranchOverride: vi.fn(),
  listSsoProviders: vi.fn(),
  createSsoProvider: vi.fn(),
  updateSsoProvider: vi.fn(),
  deleteSsoProvider: vi.fn(),
  discoverSso: vi.fn(),
}));

vi.mock("@/lib/accessApi", () => ({ accessApi: api }));

import { expectNoA11yViolations } from "@/test/a11y";
import { AccessSettings } from "../AccessSettings";

const ADMIN_ACCESS: AccessResponse = {
  workspaceId: "ws_1",
  userId: "u_owner",
  role: "admin",
  permissions: [
    "workspace.read",
    "content.contribute",
    "content.edit",
    "workspace.admin",
  ],
  isAdmin: true,
  branchOverrides: [],
};

const VIEWER_ACCESS: AccessResponse = {
  workspaceId: "ws_1",
  userId: "u_viewer",
  role: "viewer",
  permissions: ["workspace.read"],
  isAdmin: false,
  branchOverrides: [{ branchId: "node_branch", role: "viewer" }],
};

const OWNER: Member = {
  id: "m_owner",
  workspaceId: "ws_1",
  userId: "u_owner",
  email: "owner@example.com",
  fullName: "Owner Person",
  role: "admin",
  isOwner: true,
  createdAt: "2026-12-15T00:00:00Z",
  branchOverrides: [],
};

const EDITOR: Member = {
  id: "m_editor",
  workspaceId: "ws_1",
  userId: "u_editor",
  email: "editor@example.com",
  fullName: "Editor Person",
  role: "editor",
  isOwner: false,
  createdAt: "2026-12-15T00:00:00Z",
  branchOverrides: [{ branchId: "node_branch", role: "viewer" }],
};

const PROVIDER: SsoProvider = {
  id: "sso_1",
  workspaceId: "ws_1",
  name: "Acme OIDC",
  protocol: "oidc",
  enabled: true,
  issuer: "https://idp.acme.example",
  authorizationEndpoint: "https://idp.acme.example/auth",
  tokenEndpoint: "https://idp.acme.example/token",
  jwksUri: "https://idp.acme.example/jwks",
  clientId: "acme-client",
  hasClientSecret: true,
  scopes: "openid email profile",
  allowedDomains: ["acme.example"],
  defaultRole: "viewer",
  groupRoleMap: { engineers: "editor" },
  callbackUrl: "http://localhost:3300/api/v1/auth/sso/sso_1/callback",
  createdAt: "2026-12-15T00:00:00Z",
  updatedAt: "2026-12-15T00:00:00Z",
};

beforeEach(() => {
  vi.clearAllMocks();
  api.getAccess.mockResolvedValue(ADMIN_ACCESS);
  api.listMembers.mockResolvedValue([OWNER, EDITOR]);
  api.listSsoProviders.mockResolvedValue([PROVIDER]);
  api.addMember.mockResolvedValue({ ...EDITOR, id: "m_new", email: "new@example.com" });
  api.updateMemberRole.mockResolvedValue({ ...EDITOR, role: "contributor" });
  api.removeMember.mockResolvedValue(undefined);
  api.setBranchOverride.mockResolvedValue({
    branchId: "node_branch",
    role: "viewer",
  });
  api.deleteBranchOverride.mockResolvedValue(undefined);
  api.createSsoProvider.mockResolvedValue(PROVIDER);
  api.updateSsoProvider.mockResolvedValue(PROVIDER);
  api.deleteSsoProvider.mockResolvedValue(undefined);
});

describe("AccessSettings", () => {
  it("shows read-only role information to non-admin members without management controls", async () => {
    api.getAccess.mockResolvedValue(VIEWER_ACCESS);
    const { container } = render(<AccessSettings workspaceId="ws_1" />);

    expect(await screen.findByText("Your access")).toBeVisible();
    expect(screen.getByText("viewer")).toBeVisible();
    expect(screen.getByText(/workspace.read/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Add member" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add SSO provider" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove/ })).not.toBeInTheDocument();
    expect(api.listMembers).not.toHaveBeenCalled();
    expect(api.listSsoProviders).not.toHaveBeenCalled();
    await expectNoA11yViolations(container);
  }, 60000);

  it("lets workspace admins add members, change roles, manage branch overrides, and remove members", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    render(<AccessSettings workspaceId="ws_1" />);

    expect(await screen.findByText("editor@example.com")).toBeVisible();
    expect(screen.getByText("Owner Person")).toBeVisible();

    // Role change persists through the API.
    await user.click(screen.getByRole("combobox", { name: "Role for editor@example.com" }));
    await user.click(await screen.findByRole("option", { name: "contributor" }));
    await waitFor(() =>
      expect(api.updateMemberRole).toHaveBeenCalledWith("ws_1", "m_editor", "contributor"),
    );

    // Add member form.
    await user.type(screen.getByLabelText("Member email"), " new@example.com ");
    await user.click(screen.getByRole("button", { name: "Add member" }));
    await waitFor(() =>
      expect(api.addMember).toHaveBeenCalledWith("ws_1", "new@example.com", "viewer"),
    );
    expect(await screen.findByText("Member added.")).toBeVisible();

    // Branch override save and removal.
    await user.type(screen.getByLabelText("Branch node ID"), "node_1");
    await user.click(screen.getByRole("button", { name: "Save override" }));
    await waitFor(() =>
      expect(api.setBranchOverride).toHaveBeenCalledWith(
        "ws_1",
        "m_owner",
        "node_1",
        "viewer",
      ),
    );
    await user.click(
      screen.getByRole("button", {
        name: "Remove branch override for editor@example.com on node_branch",
      }),
    );
    await waitFor(() =>
      expect(api.deleteBranchOverride).toHaveBeenCalledWith("ws_1", "m_editor", "node_branch"),
    );

    // Remove member uses confirm dialog.
    await user.click(screen.getByRole("button", { name: "Remove editor@example.com" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Remove member" });
    expect(dialog).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Remove member" }));
    await waitFor(() => expect(api.removeMember).toHaveBeenCalledWith("ws_1", "m_editor"));
  });

  it("reports API errors without losing the form", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    api.addMember.mockRejectedValue({ detail: "No existing account found with that email address." });
    render(<AccessSettings workspaceId="ws_1" />);
    await screen.findByText("editor@example.com");

    await user.type(screen.getByLabelText("Member email"), "missing@example.com");
    await user.click(screen.getByRole("button", { name: "Add member" }));

    expect(await screen.findByText("No existing account found with that email address.")).toBeVisible();
    expect(screen.getByLabelText("Member email")).toBeEnabled();
  });

  it("toggles, edits without exposing or blanking the secret, and deletes SSO providers", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    render(<AccessSettings workspaceId="ws_1" />);
    await screen.findByText("Acme OIDC");

    expect(screen.getByText("Client secret saved")).toBeVisible();
    expect(screen.getByText(/Callback URL:/)).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Disable" }));
    await waitFor(() =>
      expect(api.updateSsoProvider).toHaveBeenCalledWith("ws_1", "sso_1", { enabled: false }),
    );

    await user.click(screen.getByRole("button", { name: "Edit" }));
    const secretInput = await screen.findByLabelText("Client secret");
    expect(secretInput).toHaveAttribute("type", "password");
    expect(secretInput).toHaveAttribute("placeholder", "Leave blank to keep existing secret");
    expect(secretInput).toHaveValue("");
    expect(screen.getByText(/never displayed/i)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Save provider" }));
    await waitFor(() => expect(api.updateSsoProvider).toHaveBeenCalledTimes(2));
    const updatePayload = api.updateSsoProvider.mock.calls.at(-1)?.[2];
    expect(updatePayload).not.toHaveProperty("clientSecret");
    expect(updatePayload).toMatchObject({ name: "Acme OIDC", protocol: "oidc" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Edit SSO provider" })).not.toBeInTheDocument(),
    );

    await user.click(screen.getByRole("button", { name: "Delete" }));
    await screen.findByRole("alertdialog", { name: "Delete SSO provider" });
    await user.click(screen.getByRole("button", { name: "Delete provider" }));
    await waitFor(() => expect(api.deleteSsoProvider).toHaveBeenCalledWith("ws_1", "sso_1"));
  }, 60000);

  it("creates an OIDC provider with write-only secret and group mappings", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    render(<AccessSettings workspaceId="ws_1" />);
    await screen.findByText("Acme OIDC");

    await user.click(screen.getByRole("button", { name: "Add SSO provider" }));
    const dialog = await screen.findByRole("dialog", { name: "Add SSO provider" });
    expect(dialog).toBeVisible();
    fireEvent.change(screen.getByLabelText("Provider name"), { target: { value: "Acme OIDC" } });
    fireEvent.change(screen.getByLabelText("Allowed email domains"), {
      target: { value: "acme.example, sub.acme.example" },
    });
    fireEvent.change(screen.getByLabelText("Issuer URL"), {
      target: { value: "https://idp.acme.example" },
    });
    fireEvent.change(screen.getByLabelText("Authorization endpoint"), {
      target: { value: "https://idp.acme.example/auth" },
    });
    fireEvent.change(screen.getByLabelText("Token endpoint"), {
      target: { value: "https://idp.acme.example/token" },
    });
    fireEvent.change(screen.getByLabelText("JWKS URI"), {
      target: { value: "https://idp.acme.example/jwks" },
    });
    fireEvent.change(screen.getByLabelText("Client ID"), { target: { value: "acme-client" } });
    fireEvent.change(screen.getByLabelText("Client secret"), {
      target: { value: "brand-new-secret" },
    });
    fireEvent.change(screen.getByLabelText("Group role mappings"), {
      target: { value: "engineers: editor" },
    });
    await user.click(screen.getByRole("button", { name: "Save provider" }));
    await waitFor(() =>
      expect(api.createSsoProvider).toHaveBeenCalledWith(
        "ws_1",
        expect.objectContaining({
          name: "Acme OIDC",
          protocol: "oidc",
          clientSecret: "brand-new-secret",
          allowedDomains: ["acme.example", "sub.acme.example"],
          defaultRole: "viewer",
          groupRoleMap: { engineers: "editor" },
        }),
      ),
    );
  }, 60000);

  it("shows SAML fields and rejects admin group mappings in the provider form", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    render(<AccessSettings workspaceId="ws_1" />);
    await screen.findByText("Acme OIDC");

    await user.click(screen.getByRole("button", { name: "Add SSO provider" }));
    await screen.findByRole("dialog", { name: "Add SSO provider" });
    await user.click(screen.getByRole("combobox", { name: "Protocol" }));
    await user.click(await screen.findByRole("option", { name: "SAML 2.0" }));
    expect(screen.getByLabelText("SSO URL")).toBeVisible();
    expect(screen.getByLabelText("X.509 signing certificate")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Provider name"), { target: { value: "Invalid Map" } });
    fireEvent.change(screen.getByLabelText("Allowed email domains"), {
      target: { value: "acme.example" },
    });
    fireEvent.change(screen.getByLabelText("Group role mappings"), {
      target: { value: "engineers: admin" },
    });
    await user.click(screen.getByRole("button", { name: "Save provider" }));
    expect(
      await screen.findByText(/Group role mappings must use lines like/),
    ).toBeVisible();
    expect(api.createSsoProvider).not.toHaveBeenCalled();
  }, 60000);

  it("does not fetch when no workspace is selected", () => {
    render(<AccessSettings />);
    expect(screen.getByText(/Select a workspace/)).toBeVisible();
    expect(api.getAccess).not.toHaveBeenCalled();
  });
});
