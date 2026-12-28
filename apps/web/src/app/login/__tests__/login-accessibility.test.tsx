import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations } from "@/test/a11y";

const mockRouter = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  refresh: vi.fn(),
}));
const mockAuth = vi.hoisted(() => ({
  login: vi.fn().mockResolvedValue(undefined),
  register: vi.fn().mockResolvedValue(undefined),
  loginWithGoogle: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => mockRouter,
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("next/script", () => ({
  default: () => null,
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: null,
    isAuthenticated: false,
    isLoading: false,
    login: mockAuth.login,
    register: mockAuth.register,
    loginWithGoogle: mockAuth.loginWithGoogle,
    logout: vi.fn(),
    refreshProfile: vi.fn(),
  }),
}));

import LoginPage from "../page";

/**
 * LSI-047 automated accessibility gate — login surface.
 *
 * Verifies the sign-in and account-creation modes expose labelled controls,
 * reachable actions, and zero axe violations. Browser-only checks (contrast,
 * real screen readers, touch) remain in the optional checklist in
 * `docs/integration/evidence/LSI-047.md`.
 */
describe("LSI-047 automated accessibility — login surface", () => {
  it("passes axe on the sign-in mode and exposes labelled controls", async () => {
    const { container } = render(<LoginPage />);

    const email = await screen.findByLabelText("Email Address");
    const password = screen.getByLabelText("Password");
    expect(email).toBeVisible();
    expect(password).toBeVisible();
    expect(screen.getByRole("button", { name: "Sign In" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Show password" })).toBeInTheDocument();

    await expectNoA11yViolations(container);
  });

  it("passes axe in create-account mode and keeps actions live", async () => {
    const user = userEvent.setup();
    const { container } = render(<LoginPage />);

    await user.click(await screen.findByRole("tab", { name: "Create Account" }));

    expect(screen.getByLabelText(/Full Name/)).toBeVisible();
    expect(screen.getByLabelText("Email Address")).toBeVisible();
    expect(screen.getByLabelText("Password")).toBeVisible();

    await expectNoA11yViolations(container);

    // A dead-action check: filling the demo credentials updates the fields.
    await user.click(screen.getByRole("button", { name: "Fill Admin Demo" }));
    await waitFor(() =>
      expect(screen.getByLabelText("Email Address")).toHaveValue(
        "admin@graphmind.dev",
      ),
    );
  });

  it("announces a validation error with an alert and keeps the form usable", async () => {
    const user = userEvent.setup();
    const { container } = render(<LoginPage />);

    await user.type(await screen.findByLabelText("Email Address"), "a@b.com");
    await user.type(screen.getByLabelText("Password"), "short");
    await user.click(screen.getByRole("button", { name: "Sign In" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/at least 8 characters/i);
    await expectNoA11yViolations(container);
  });
});
