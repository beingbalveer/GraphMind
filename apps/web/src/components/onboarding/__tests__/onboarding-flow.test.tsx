import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations } from "@/test/a11y";
import { OnboardingFlow } from "../OnboardingFlow";
import * as onboardingApi from "@/lib/onboardingApi";
import type { CareerTemplate, OnboardingState } from "@/lib/onboardingApi";
import type { JobSnapshot } from "@/lib/roadmapTypes";

const mock = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  job: null as unknown,
  events: [] as unknown[],
  answer: vi.fn(),
  cancel: vi.fn(),
  retry: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mock.push, replace: mock.replace }),
}));

vi.mock("@/lib/onboardingApi", () => ({
  getOnboardingState: vi.fn(),
  listCareerTemplates: vi.fn(),
  submitOnboarding: vi.fn(),
  skipOnboarding: vi.fn(),
}));

vi.mock("@/hooks/useRoadmapJob", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/hooks/useRoadmapJob")>();
  return {
    ...actual,
    useRoadmapJob: (id: string | null) => ({
      job: id ? mock.job : null,
      events: id ? mock.events : [],
      connection: "live",
      error: null,
      cancel: mock.cancel,
      retry: mock.retry,
      answer: mock.answer,
    }),
  };
});

const templates: CareerTemplate[] = [
  {
    id: "backend-engineer",
    title: "Backend Engineer",
    summary: "Build and operate production APIs.",
    outcome: "Design, build, and deploy backend services.",
    category: "engineering",
    phases: [
      {
        id: "python-foundations",
        title: "Python Foundations",
        summary: "Core Python.",
        topicIds: ["python-basics"],
      },
    ],
    topics: [
      {
        id: "python-basics",
        title: "Python Basics",
        phaseId: "python-foundations",
        summary: "Variables and functions.",
        prerequisites: [],
        estimatedMinutes: 60,
      },
    ],
  },
];

const freshState: OnboardingState = {
  needsOnboarding: true,
  status: "not_started",
  goal: null,
  level: null,
  minutesPerDay: null,
  careerTemplateId: null,
  roadmapJobId: null,
  workspaceId: null,
  job: null,
};

function runningJob(overrides: Partial<JobSnapshot> = {}): JobSnapshot {
  return {
    id: "job-1",
    operation: "generate",
    title: "Backend Engineer roadmap",
    status: "running",
    stage: "research",
    startupReady: true,
    summary: "Researching the path",
    question: null,
    questionCount: 0,
    error: null,
    result: null,
    lastSequence: 4,
    createdAt: "now",
    updatedAt: "now",
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mock.job = null;
  mock.events = [];
  mock.answer.mockResolvedValue(undefined);
  mock.cancel.mockResolvedValue(undefined);
  mock.retry.mockResolvedValue(undefined);
  vi.mocked(onboardingApi.getOnboardingState).mockResolvedValue(freshState);
  vi.mocked(onboardingApi.listCareerTemplates).mockResolvedValue(templates);
});

describe("OnboardingFlow", () => {
  it("renders accessible 3-question steps with validation, template picker, and review", async () => {
    const user = userEvent.setup();
    const { container } = render(<OnboardingFlow />);

    expect(
      await screen.findByRole("heading", { name: "What do you want to learn?" }),
    ).toBeVisible();
    expect(screen.getByText("Step 1 of 3")).toBeVisible();
    const goal = screen.getByLabelText("Learning goal");
    expect(goal).toBeVisible();
    await expectNoA11yViolations(container);

    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 10 characters/i);

    await user.click(screen.getByRole("button", { name: /Backend Engineer/ }));
    expect(goal).toHaveValue("Design, build, and deploy backend services.");
    expect(
      screen.getByRole("button", { name: /Backend Engineer/ }),
    ).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(
      await screen.findByRole("heading", { name: "What is your current level?" }),
    ).toBeVisible();
    expect(screen.getByText("Step 2 of 3")).toBeVisible();
    await user.click(screen.getByRole("tab", { name: "Intermediate" }));
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(
      await screen.findByRole("heading", {
        name: "How much time can you study each day?",
      }),
    ).toBeVisible();
    expect(screen.getByText("Step 3 of 3")).toBeVisible();
    await user.click(screen.getByRole("tab", { name: "60 min" }));
    await user.click(screen.getByRole("button", { name: "Continue" }));

    expect(
      await screen.findByRole("heading", { name: "Review your answers" }),
    ).toBeVisible();
    expect(screen.getByText("Backend Engineer", { selector: "dd" })).toBeVisible();
    expect(screen.getByText("Intermediate")).toBeVisible();
    expect(screen.getByText(/60 minutes/)).toBeVisible();
    await expectNoA11yViolations(container);
  });

  it("submits once with a stable idempotency key and shows honest failure/retry/completion states", async () => {
    const user = userEvent.setup();
    vi.mocked(onboardingApi.submitOnboarding).mockResolvedValue({
      needsOnboarding: false,
      status: "in_progress",
      goal: "Learn backend engineering with Python",
      level: "intermediate",
      minutesPerDay: 60,
      careerTemplateId: null,
      roadmapJobId: "job-1",
      workspaceId: null,
      job: runningJob(),
    });
    mock.job = runningJob();
    const { rerender } = render(<OnboardingFlow />);

    await screen.findByRole("heading", { name: "What do you want to learn?" });
    await user.type(
      screen.getByLabelText("Learning goal"),
      "Learn backend engineering with Python",
    );
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(screen.getByRole("tab", { name: "Intermediate" }));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(screen.getByRole("tab", { name: "60 min" }));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(
      await screen.findByRole("button", { name: "Create my roadmap" }),
    );

    await waitFor(() =>
      expect(onboardingApi.submitOnboarding).toHaveBeenCalledTimes(1),
    );
    const [body, key] = vi.mocked(onboardingApi.submitOnboarding).mock.calls[0];
    expect(body).toEqual({
      goal: "Learn backend engineering with Python",
      level: "intermediate",
      minutesPerDay: 60,
      careerTemplateId: null,
    });
    expect(typeof key).toBe("string");
    expect(await screen.findByRole("button", { name: "Continue in background" })).toBeVisible();

    mock.job = runningJob({
      status: "failed",
      error: {
        code: "MODEL_NOT_CONFIGURED",
        message:
          "Configure the selected roadmap generation provider and retry.",
        recoverable: true,
        nextAction: "retry",
      },
    });
    rerender(<OnboardingFlow />);
    expect(await screen.findByText("Provider not configured")).toBeVisible();
    expect(screen.getByRole("button", { name: "Go to dashboard" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry generation" }));
    expect(mock.retry).toHaveBeenCalledTimes(1);

    expect(screen.queryByText(/fake|placeholder content generated/i)).not.toBeInTheDocument();

    mock.job = runningJob({
      status: "completed",
      stage: "publish",
      result: {
        workspaceId: "ws-onboarded",
        roadmapId: "roadmap-1",
        revisionId: "rev-1",
        kind: "published",
        proposalState: null,
      },
    });
    rerender(<OnboardingFlow />);
    await waitFor(() =>
      expect(mock.replace).toHaveBeenCalledWith("/w/ws-onboarded"),
    );
  });

  it("reuses the same idempotency key when retrying a failed submission", async () => {
    const user = userEvent.setup();
    vi.mocked(onboardingApi.submitOnboarding)
      .mockRejectedValueOnce(new Error("Network timeout"))
      .mockResolvedValueOnce({
        needsOnboarding: false,
        status: "in_progress",
        goal: "Learn backend engineering with Python",
        level: "beginner",
        minutesPerDay: 30,
        careerTemplateId: null,
        roadmapJobId: "job-1",
        workspaceId: null,
        job: runningJob(),
      });
    mock.job = runningJob();
    render(<OnboardingFlow />);

    await screen.findByRole("heading", { name: "What do you want to learn?" });
    await user.type(
      screen.getByLabelText("Learning goal"),
      "Learn backend engineering with Python",
    );
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.click(
      await screen.findByRole("button", { name: "Create my roadmap" }),
    );

    expect(await screen.findByText("Network timeout")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(onboardingApi.submitOnboarding).toHaveBeenCalledTimes(2),
    );
    expect(
      vi.mocked(onboardingApi.submitOnboarding).mock.calls[0][1],
    ).toBe(vi.mocked(onboardingApi.submitOnboarding).mock.calls[1][1]);
  });

  it("persists Skip for now and returns to the dashboard", async () => {
    const user = userEvent.setup();
    vi.mocked(onboardingApi.skipOnboarding).mockResolvedValue({
      ...freshState,
      needsOnboarding: false,
      status: "skipped",
    });
    render(<OnboardingFlow />);
    await screen.findByRole("heading", { name: "What do you want to learn?" });
    await user.click(screen.getByRole("button", { name: "Skip for now" }));
    await waitFor(() => expect(onboardingApi.skipOnboarding).toHaveBeenCalledTimes(1));
    expect(mock.push).toHaveBeenCalledWith("/");
  });

  it("resumes a linked in-progress job on reload without asking again", async () => {
    vi.mocked(onboardingApi.getOnboardingState).mockResolvedValue({
      ...freshState,
      needsOnboarding: false,
      status: "in_progress",
      goal: "Learn backend engineering with Python",
      level: "intermediate",
      minutesPerDay: 30,
      careerTemplateId: "backend-engineer",
      roadmapJobId: "job-resume",
      job: runningJob({ id: "job-resume" }),
    });
    mock.job = runningJob({ id: "job-resume" });
    render(<OnboardingFlow />);
    expect(
      await screen.findByText(/Resumed your in-progress generation/i),
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "Building your first roadmap" }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Continue in background" })).toBeVisible();
  });

  it("shows completed and skipped states without re-gating existing choices", async () => {
    const user = userEvent.setup();
    vi.mocked(onboardingApi.getOnboardingState).mockResolvedValueOnce({
      ...freshState,
      needsOnboarding: false,
      status: "skipped",
    });
    const { unmount } = render(<OnboardingFlow />);
    expect(await screen.findByText("Onboarding skipped")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Set a learning goal" }));
    expect(
      await screen.findByRole("heading", { name: "What do you want to learn?" }),
    ).toBeVisible();
    unmount();

    vi.mocked(onboardingApi.getOnboardingState).mockResolvedValueOnce({
      ...freshState,
      needsOnboarding: false,
      status: "completed",
      workspaceId: "ws-done",
      roadmapJobId: "job-done",
    });
    render(<OnboardingFlow />);
    expect(await screen.findByText("Your roadmap is ready")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Open your roadmap" }));
    expect(mock.push).toHaveBeenCalledWith("/w/ws-done");
  });
});
