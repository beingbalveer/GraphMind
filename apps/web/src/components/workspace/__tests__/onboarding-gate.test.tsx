import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { WorkspaceDashboard } from "../WorkspaceDashboard";
import * as workspaceApi from "@/lib/workspaceApi";
import * as onboardingApi from "@/lib/onboardingApi";
import type { OnboardingState } from "@/lib/onboardingApi";

const mockPush = vi.fn();
const mockReplace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush, replace: mockReplace }),
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-1", email: "test@graphmind.app", fullName: "Test User", provider: "google" },
    logout: vi.fn(),
  }),
}));

const existingState: OnboardingState = {
  needsOnboarding: false,
  status: "completed",
  goal: "Learn backend engineering",
  level: "beginner",
  minutesPerDay: 30,
  careerTemplateId: null,
  roadmapJobId: null,
  workspaceId: "ws-1",
  job: null,
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(workspaceApi, "fetchWorkspaces").mockResolvedValue([]);
});

describe("WorkspaceDashboard onboarding gate", () => {
  it("redirects to /onboarding only on an explicit needsOnboarding response", async () => {
    vi.spyOn(onboardingApi, "getOnboardingState").mockResolvedValue({
      ...existingState,
      needsOnboarding: true,
      status: "not_started",
      workspaceId: null,
    });
    render(<WorkspaceDashboard />);
    await waitFor(() =>
      expect(mockReplace).toHaveBeenCalledWith("/onboarding"),
    );
  });

  it("does not redirect existing users whose onboarding is complete", async () => {
    vi.spyOn(onboardingApi, "getOnboardingState").mockResolvedValue(existingState);
    render(<WorkspaceDashboard />);
    expect(await screen.findByText(/start your learning journey/i)).toBeVisible();
    expect(mockReplace).not.toHaveBeenCalled();
  });

  it("fails open to the dashboard when onboarding status is unavailable", async () => {
    vi.spyOn(onboardingApi, "getOnboardingState").mockRejectedValue(
      new Error("Status unavailable"),
    );
    render(<WorkspaceDashboard />);
    expect(await screen.findByText(/start your learning journey/i)).toBeVisible();
    expect(mockReplace).not.toHaveBeenCalled();
  });

  it("links to the canonical career templates route", async () => {
    const user = userEvent.setup();
    vi.spyOn(onboardingApi, "getOnboardingState").mockResolvedValue(existingState);
    render(<WorkspaceDashboard />);
    await screen.findByText(/start your learning journey/i);
    await user.click(screen.getByRole("button", { name: "Career templates" }));
    expect(mockPush).toHaveBeenCalledWith("/templates");
  });
});
