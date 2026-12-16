import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations } from "@/test/a11y";
import { CareerTemplatesView } from "../CareerTemplatesView";
import * as onboardingApi from "@/lib/onboardingApi";
import type { CareerTemplate } from "@/lib/onboardingApi";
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
  listCareerTemplates: vi.fn(),
  createRoadmapFromTemplate: vi.fn(),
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

function template(
  id: string,
  title: string,
  summary: string,
  outcome: string,
  topicTitle: string,
  secondTopic?: string,
): CareerTemplate {
  const topicIds = secondTopic ? [id + "-basics", id + "-next"] : [id + "-basics"];
  const topics: CareerTemplate["topics"] = [
    {
      id: id + "-basics",
      title: topicTitle,
      phaseId: id + "-phase",
      summary: `Learn ${topicTitle}.`,
      prerequisites: [],
      estimatedMinutes: 60,
    },
  ];
  if (secondTopic) {
    topics.push({
      id: id + "-next",
      title: secondTopic,
      phaseId: id + "-phase",
      summary: `Learn ${secondTopic}.`,
      prerequisites: [id + "-basics"],
      estimatedMinutes: 90,
    });
  }
  return {
    id,
    title,
    summary,
    outcome,
    category: "engineering",
    phases: [
      {
        id: id + "-phase",
        title: `${title} Foundations`,
        summary: `Core ${title} topics.`,
        topicIds,
      },
    ],
    topics,
  };
}

const templates: CareerTemplate[] = [
  template(
    "backend-engineer",
    "Backend Engineer",
    "Build production APIs.",
    "Ship backend services.",
    "Python Basics",
    "FastAPI Basics",
  ),
  template(
    "ai-engineer",
    "AI Engineer",
    "Build LLM applications.",
    "Ship evaluated AI applications.",
    "Linear Algebra",
    "Retrieval-Augmented Generation",
  ),
  template("full-stack", "Full Stack", "Build web apps.", "Ship web apps.", "HTML Semantics"),
  template("data-scientist", "Data Scientist", "Analyze data.", "Ship data projects.", "Descriptive Statistics"),
];

function runningJob(overrides: Partial<JobSnapshot> = {}): JobSnapshot {
  return {
    id: "job-template",
    operation: "generate",
    title: "Backend Engineer roadmap",
    status: "running",
    stage: "compose",
    startupReady: true,
    summary: "Building your curriculum",
    question: null,
    questionCount: 0,
    error: null,
    result: null,
    lastSequence: 3,
    createdAt: "now",
    updatedAt: "now",
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mock.job = null;
  mock.events = [];
  vi.mocked(onboardingApi.listCareerTemplates).mockResolvedValue(templates);
});

describe("CareerTemplatesView", () => {
  it("lists all four templates, previews phases/topics/prerequisites, and passes axe", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <CareerTemplatesView initialTemplateId="backend-engineer" />,
    );

    expect(
      await screen.findByRole("heading", { name: "Backend Engineer", level: 2 }),
    ).toBeVisible();
    for (const title of ["Backend Engineer", "AI Engineer", "Full Stack", "Data Scientist"]) {
      expect(screen.getByRole("button", { name: new RegExp(title) })).toBeVisible();
    }
    expect(screen.getByText("Python Basics")).toBeVisible();
    expect(screen.getByText("No prerequisites — start here")).toBeVisible();
    expect(screen.getByText("Prerequisites: Python Basics")).toBeVisible();
    expect(screen.getByText("Phases and prerequisites")).toBeVisible();
    await expectNoA11yViolations(container);

    await user.click(screen.getByRole("button", { name: /AI Engineer/ }));
    expect(
      await screen.findByRole("heading", { name: "AI Engineer", level: 2 }),
    ).toBeVisible();
    expect(screen.getByText("Retrieval-Augmented Generation")).toBeVisible();
    expect(screen.getByText("Prerequisites: Linear Algebra")).toBeVisible();
    expect(
      screen.getByRole("button", { name: /AI Engineer/ }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("generates from the selected template with provenance, reuses the key on retry, and opens the completed workspace", async () => {
    const user = userEvent.setup();
    vi.mocked(onboardingApi.createRoadmapFromTemplate)
      .mockRejectedValueOnce(new Error("Network timeout"))
      .mockResolvedValueOnce(runningJob({ id: "job-template" }));
    mock.job = runningJob();
    const { rerender } = render(
      <CareerTemplatesView initialTemplateId="backend-engineer" />,
    );
    await screen.findByRole("heading", { name: "Backend Engineer", level: 2 });

    await user.click(screen.getByRole("tab", { name: "Intermediate" }));
    await user.click(screen.getByRole("tab", { name: "15 min" }));
    await user.type(
      screen.getByLabelText(/Customize your goal/),
      "Focus on production APIs",
    );
    await user.click(
      screen.getByRole("button", { name: "Create roadmap from this template" }),
    );
    expect(await screen.findByText("Network timeout")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(onboardingApi.createRoadmapFromTemplate).toHaveBeenCalledTimes(2),
    );
    const [firstCall, secondCall] =
      vi.mocked(onboardingApi.createRoadmapFromTemplate).mock.calls;
    expect(firstCall[0]).toBe("backend-engineer");
    expect(firstCall[1]).toEqual({
      level: "intermediate",
      minutesPerDay: 15,
      goal: "Focus on production APIs",
    });
    expect(firstCall[2]).toBe(secondCall[2]);
    expect(await screen.findByRole("button", { name: "Continue in background" })).toBeVisible();

    mock.job = runningJob({
      status: "completed",
      stage: "publish",
      result: {
        workspaceId: "ws-template",
        roadmapId: "roadmap-1",
        revisionId: "rev-1",
        kind: "published",
        proposalState: null,
      },
    });
    rerender(<CareerTemplatesView initialTemplateId="backend-engineer" />);
    await waitFor(() =>
      expect(mock.push).toHaveBeenCalledWith("/w/ws-template"),
    );
  });

  it("rejects a short custom goal without starting a job", async () => {
    const user = userEvent.setup();
    render(<CareerTemplatesView initialTemplateId="data-scientist" />);
    await screen.findByRole("heading", { name: "Data Scientist", level: 2 });
    await user.type(screen.getByLabelText(/Customize your goal/), "short");
    await user.click(
      screen.getByRole("button", { name: "Create roadmap from this template" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 10 characters/i);
    expect(onboardingApi.createRoadmapFromTemplate).not.toHaveBeenCalled();
  });

  it("shows an honest provider error with settings guidance and allows editing the template request", async () => {
    const user = userEvent.setup();
    vi.mocked(onboardingApi.createRoadmapFromTemplate).mockResolvedValue(
      runningJob({ id: "job-template" }),
    );
    mock.job = runningJob({
      id: "job-template",
      status: "failed",
      error: {
        code: "MODEL_NOT_CONFIGURED",
        message: "Configure the selected roadmap generation provider and retry.",
        recoverable: true,
        nextAction: "retry",
      },
    });
    render(<CareerTemplatesView initialTemplateId="full-stack" />);
    await screen.findByRole("heading", { name: "Full Stack", level: 2 });
    await user.click(
      screen.getByRole("button", { name: "Create roadmap from this template" }),
    );
    expect(await screen.findByText("Provider not configured")).toBeVisible();
    expect(screen.getByRole("button", { name: "Go to dashboard" })).toBeVisible();
    await user.click(
      screen.getByRole("button", { name: "Edit template request" }),
    );
    expect(
      await screen.findByRole("heading", {
        name: "Generate a roadmap from this template",
      }),
    ).toBeVisible();
  });
});
