import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { buildSsoStartUrl } from "@/lib/accessApi";

const mockRouter = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  refresh: vi.fn(),
}));
const mockDiscover = vi.hoisted(() => vi.fn());
let searchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => mockRouter,
  useSearchParams: () => searchParams,
}));

vi.mock("next/script", () => ({
  default: () => null,
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: null,
    isAuthenticated: false,
    isLoading: false,
    login: vi.fn(),
    register: vi.fn(),
    loginWithGoogle: vi.fn(),
    logout: vi.fn(),
    refreshProfile: vi.fn(),
  }),
}));

vi.mock("@/lib/accessApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/accessApi")>();
  return {
    ...actual,
    accessApi: { ...actual.accessApi, discoverSso: mockDiscover },
  };
});

import LoginPage from "../page";

describe("Login page enterprise SSO discovery", () => {
  beforeEach(() => {
    searchParams = new URLSearchParams();
    mockDiscover.mockReset();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("discovers a provider by email domain and starts the SSO flow with sanitized next", async () => {
    searchParams = new URLSearchParams("next=/w/ws_1");
    mockDiscover.mockResolvedValue({
      domain: "acme.example",
      provider: {
        providerId: "sso_1",
        name: "Acme SSO",
        protocol: "oidc",
        startUrl: "/api/v1/auth/sso/sso_1/start",
      },
      providers: [
        {
          providerId: "sso_1",
          name: "Acme SSO",
          protocol: "oidc",
          startUrl: "/api/v1/auth/sso/sso_1/start",
        },
      ],
    });
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    const user = userEvent.setup();
    render(<LoginPage />);

    await user.type(await screen.findByLabelText("Email Address"), "alice@acme.example");
    await user.click(screen.getByRole("button", { name: "Continue with SSO" }));

    await waitFor(() => expect(mockDiscover).toHaveBeenCalledWith("alice@acme.example"));
    const providerButton = await screen.findByRole("button", { name: "Continue with Acme SSO" });
    expect(providerButton).toBeVisible();
    await user.click(providerButton);

    expect(assign).toHaveBeenCalledWith(
      "/api/v1/auth/sso/sso_1/start?next=%2Fw%2Fws_1",
    );
  });

  it("rejects hostile next paths when building the SSO start URL", async () => {
    searchParams = new URLSearchParams("next=//evil.example/steal");
    mockDiscover.mockResolvedValue({
      domain: "acme.example",
      provider: {
        providerId: "sso_1",
        name: "Acme SSO",
        protocol: "saml",
        startUrl: "/api/v1/auth/sso/sso_1/start",
      },
      providers: [],
    });
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    const user = userEvent.setup();
    render(<LoginPage />);

    await user.type(await screen.findByLabelText("Email Address"), "alice@acme.example");
    await user.click(screen.getByRole("button", { name: "Continue with SSO" }));
    await user.click(await screen.findByRole("button", { name: "Continue with Acme SSO" }));
    expect(assign).toHaveBeenCalledWith("/api/v1/auth/sso/sso_1/start?next=%2F");
    expect(buildSsoStartUrl("/api/v1/auth/sso/sso_1/start", "//evil.example")).toBe(
      "/api/v1/auth/sso/sso_1/start?next=%2F",
    );
    expect(buildSsoStartUrl("/api/v1/auth/sso/sso_1/start", "/w/ok?x=1")).toBe(
      "/api/v1/auth/sso/sso_1/start?next=%2Fw%2Fok%3Fx%3D1",
    );
  });

  it("shows errors for missing email, unknown domain, and discovery failures without breaking password login", async () => {
    mockDiscover.mockResolvedValue({ domain: "unknown.example", provider: null, providers: [] });
    const user = userEvent.setup();
    render(<LoginPage />);

    // Existing email/password controls remain present.
    expect(await screen.findByLabelText("Password")).toBeVisible();
    expect(screen.getByRole("button", { name: "Sign In" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Continue with SSO" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/work email/i);
    expect(mockDiscover).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText("Email Address"), "bob@unknown.example");
    await user.click(screen.getByRole("button", { name: "Continue with SSO" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/No SSO provider/i);
    expect(
      screen.queryByRole("button", { name: "Continue with Acme SSO" }),
    ).not.toBeInTheDocument();

    mockDiscover.mockRejectedValue({ detail: "SSO discovery temporarily unavailable." });
    await user.click(screen.getByRole("button", { name: "Continue with SSO" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "SSO discovery temporarily unavailable.",
    );
    expect(screen.getByRole("button", { name: "Sign In" })).toBeEnabled();
  });
});
