import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  TeachBackEvaluation,
  TeachBackEvaluationPayload,
  TeachBackSession,
} from "@graphmind/shared";
import { TeachBackModal } from "../TeachBackModal";
import * as teachBackApi from "@/lib/teachBackApi";

vi.mock("@/lib/teachBackApi", () => ({
  listTeachBackSessions: vi.fn(),
  getTeachBackSession: vi.fn(),
  startTeachBackSession: vi.fn(),
  evaluateTeachBackSession: vi.fn(),
  completeTeachBackSession: vi.fn(),
}));

function makeEvaluation(
  overrides: Partial<TeachBackEvaluation> & {
    evaluation?: Partial<TeachBackEvaluationPayload>;
  } = {}
): TeachBackEvaluation {
  const { evaluation: evaluationOverrides, ...rest } = overrides;
  return {
    id: "tbe_1",
    sessionId: "tb_1",
    revision: 1,
    explanation: "First explanation.",
    evaluation: {
      verdict: "needs_revision",
      strengths: ["Mentions WAL is a log."],
      jargonTerms: [],
      gaps: ["Does not explain crash replay."],
      probingQuestions: ["What happens on restart?"],
      summary: "Partial summary.",
      ...evaluationOverrides,
    },
    adequate: false,
    provider: "mock",
    model: "mock-model",
    createdAt: "2026-12-15T00:00:00.000Z",
    ...rest,
  };
}

function makeSession(overrides: Partial<TeachBackSession> = {}): TeachBackSession {
  return {
    id: "tb_1",
    workspaceId: "ws_1",
    nodeId: "node_1",
    status: "active",
    completedAt: null,
    completedByEvaluationId: null,
    evaluations: [],
    latestEvaluation: null,
    canComplete: false,
    createdAt: "2026-12-15T00:00:00.000Z",
    updatedAt: "2026-12-15T00:00:00.000Z",
    ...overrides,
  };
}

function renderModal(
  props: Partial<React.ComponentProps<typeof TeachBackModal>> = {}
) {
  return render(
    <TeachBackModal
      isOpen={true}
      onClose={vi.fn()}
      workspaceId="ws_1"
      nodeId="node_1"
      sourcePreview="PostgreSQL WAL explanation"
      {...props}
    />
  );
}

describe("TeachBackModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(teachBackApi.listTeachBackSessions).mockResolvedValue([]);
  });

  it("shows a load error with retry and recovers", async () => {
    const user = userEvent.setup();
    vi.mocked(teachBackApi.listTeachBackSessions)
      .mockRejectedValueOnce(new Error("Network unavailable"))
      .mockResolvedValueOnce([]);

    renderModal();

    expect(await screen.findByText("Network unavailable")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(
      await screen.findByRole("button", { name: "Start teach-back" })
    ).toBeVisible();
    expect(teachBackApi.listTeachBackSessions).toHaveBeenCalledTimes(2);
  });

  it("starts a persisted session and validates an empty explanation", async () => {
    const user = userEvent.setup();
    vi.mocked(teachBackApi.startTeachBackSession).mockResolvedValueOnce(
      makeSession()
    );

    renderModal();

    await user.click(
      await screen.findByRole("button", { name: "Start teach-back" })
    );

    await waitFor(() => {
      expect(teachBackApi.startTeachBackSession).toHaveBeenCalledWith(
        "ws_1",
        "node_1"
      );
    });
    expect(await screen.findByLabelText("Your explanation")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Get feedback" }));
    expect(
      await screen.findByText("Write your explanation before asking for feedback.")
    ).toBeVisible();
    expect(teachBackApi.evaluateTeachBackSession).not.toHaveBeenCalled();
  });

  it("renders partial and jargon-heavy feedback with accessible sections", async () => {
    const evaluation = makeEvaluation({
      explanation: "WAL is an FSM thing.",
      evaluation: {
        verdict: "needs_revision",
        strengths: ["Names WAL."],
        jargonTerms: [
          {
            term: "FSM",
            explanation: "Used without explaining crash recovery.",
          },
        ],
        gaps: ["No explanation of log replay."],
        probingQuestions: ["What is replayed after a crash?"],
        summary: "Mostly jargon without a plain-language model.",
      },
    });
    vi.mocked(teachBackApi.listTeachBackSessions).mockResolvedValueOnce([
      makeSession({ evaluations: [evaluation], latestEvaluation: evaluation }),
    ]);

    renderModal();

    const latest = await screen.findByTestId("teach-back-latest-evaluation");
    expect(
      within(latest).getByRole("heading", { name: "What you got right" })
    ).toBeVisible();
    expect(within(latest).getByText("Names WAL.")).toBeVisible();
    expect(
      within(latest).getByRole("heading", { name: "Jargon to examine" })
    ).toBeVisible();
    expect(within(latest).getByText("FSM:")).toBeVisible();
    expect(
      within(latest).getByText("Used without explaining crash recovery.")
    ).toBeVisible();
    expect(within(latest).getByRole("heading", { name: "Gaps" })).toBeVisible();
    expect(within(latest).getByText("No explanation of log replay.")).toBeVisible();
    expect(
      within(latest).getByRole("heading", { name: "Probing questions" })
    ).toBeVisible();
    expect(
      within(latest).getByText("What is replayed after a crash?")
    ).toBeVisible();
    expect(within(latest).getByText("Needs revision")).toBeVisible();
    expect(within(latest).getByText("Revision 1")).toBeVisible();
    expect(
      screen.getByText(/does not claim topic or concept mastery/i)
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Mark teach-back complete" })
    ).toBeDisabled();
    expect(
      screen.getByText(
        /Available after an Adequate evaluation with no gaps or jargon flagged/i
      )
    ).toBeVisible();
  });

  it("renders an adequate evaluation with no gaps or jargon and completion enabled", async () => {
    const evaluation = makeEvaluation({
      adequate: true,
      explanation: "WAL logs changes before data pages and replays after a crash.",
      evaluation: {
        verdict: "adequate",
        strengths: ["Explains durable logging and crash replay."],
        jargonTerms: [],
        gaps: [],
        probingQuestions: ["When would a checkpoint shorten recovery?"],
        summary: "Accurate plain-language explanation.",
      },
    });
    vi.mocked(teachBackApi.listTeachBackSessions).mockResolvedValueOnce([
      makeSession({
        evaluations: [evaluation],
        latestEvaluation: evaluation,
        canComplete: true,
      }),
    ]);

    renderModal();

    const latest = await screen.findByTestId("teach-back-latest-evaluation");
    expect(within(latest).getByText("Adequate")).toBeVisible();
    expect(within(latest).getByText("No gaps flagged.")).toBeVisible();
    expect(within(latest).getByText("No jargon flagged.")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Mark teach-back complete" })
    ).toBeEnabled();
  });

  it("submits a revision with provider config and preserves evaluation history", async () => {
    const user = userEvent.setup();
    const first = makeEvaluation({
      id: "tbe_1",
      revision: 1,
      explanation: "First try explanation.",
    });
    const second = makeEvaluation({
      id: "tbe_2",
      revision: 2,
      explanation: "Revised explanation in my own words.",
      adequate: true,
      evaluation: {
        verdict: "adequate",
        strengths: ["Accurate and plain."],
        jargonTerms: [],
        gaps: [],
        probingQuestions: ["How does a checkpoint affect replay?"],
        summary: "Revised summary is clear.",
      },
    });
    vi.mocked(teachBackApi.listTeachBackSessions).mockResolvedValueOnce([
      makeSession({ evaluations: [first], latestEvaluation: first }),
    ]);
    vi.mocked(teachBackApi.evaluateTeachBackSession).mockResolvedValueOnce(
      second
    );

    renderModal({
      generationConfig: {
        provider: "openai",
        model: "gpt-test",
        apiKey: "sk-test-key",
        baseUrl: "http://localhost:11434/v1",
      },
    });

    const textarea = await screen.findByLabelText("Revise your explanation");
    expect(textarea).toHaveValue("First try explanation.");
    await user.clear(textarea);
    await user.type(textarea, "  Revised explanation in my own words.  ");
    await user.click(screen.getByRole("button", { name: "Evaluate revision" }));

    await waitFor(() => {
      expect(teachBackApi.evaluateTeachBackSession).toHaveBeenCalledWith(
        "ws_1",
        "node_1",
        "tb_1",
        {
          explanation: "Revised explanation in my own words.",
          provider: "openai",
          model: "gpt-test",
          apiKey: "sk-test-key",
          baseUrl: "http://localhost:11434/v1",
        }
      );
    });

    const latest = await screen.findByTestId("teach-back-latest-evaluation");
    expect(within(latest).getByText("Adequate")).toBeVisible();
    expect(within(latest).getByText("Revised summary is clear.")).toBeVisible();

    const history = screen.getByRole("region", { name: "Revision history" });
    expect(within(history).getByText("Revision 1")).toBeVisible();
    expect(within(history).getByText("Revision 2")).toBeVisible();
    expect(within(history).getByText("First try explanation.")).toBeVisible();
    expect(
      within(history).getByText("Revised explanation in my own words.")
    ).toBeVisible();
    expect(within(history).getByText("Partial summary.")).toBeVisible();
    expect(within(history).getByText("Revised summary is clear.")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Mark teach-back complete" })
    ).toBeEnabled();
  });

  it("preserves the explanation on evaluation error and retries it", async () => {
    const user = userEvent.setup();
    const evaluation = makeEvaluation({
      adequate: true,
      evaluation: {
        verdict: "adequate",
        strengths: ["Accurate."],
        jargonTerms: [],
        gaps: [],
        probingQuestions: ["What about checkpoints?"],
        summary: "Retried evaluation summary.",
      },
    });
    vi.mocked(teachBackApi.listTeachBackSessions).mockResolvedValueOnce([
      makeSession(),
    ]);
    vi.mocked(teachBackApi.evaluateTeachBackSession)
      .mockRejectedValueOnce(new Error("Evaluation unavailable"))
      .mockResolvedValueOnce(evaluation);

    renderModal();

    const textarea = await screen.findByLabelText("Your explanation");
    await user.type(textarea, "Draft explanation in my words.");
    await user.click(screen.getByRole("button", { name: "Get feedback" }));

    expect(await screen.findByText("Evaluation unavailable")).toBeVisible();
    expect(textarea).toHaveValue("Draft explanation in my words.");

    await user.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(teachBackApi.evaluateTeachBackSession).toHaveBeenCalledTimes(2);
    });
    const latest = await screen.findByTestId("teach-back-latest-evaluation");
    expect(within(latest).getByText("Retried evaluation summary.")).toBeVisible();
    expect(screen.queryByText("Evaluation unavailable")).not.toBeInTheDocument();
  });

  it("gates completion, retries completion errors, and can start another session", async () => {
    const user = userEvent.setup();
    const first = makeEvaluation({ id: "tbe_1", revision: 1 });
    const good = makeEvaluation({
      id: "tbe_2",
      revision: 2,
      explanation: "Revised explanation.",
      adequate: true,
      evaluation: {
        verdict: "adequate",
        strengths: ["Clear model."],
        jargonTerms: [],
        gaps: [],
        probingQuestions: ["How does replay work?"],
        summary: "Good summary.",
      },
    });
    const completed = makeSession({
      status: "completed",
      completedAt: "2026-12-15T01:00:00.000Z",
      completedByEvaluationId: "tbe_2",
      evaluations: [first, good],
      latestEvaluation: good,
      canComplete: false,
    });
    vi.mocked(teachBackApi.listTeachBackSessions).mockResolvedValueOnce([
      makeSession({ evaluations: [first], latestEvaluation: first }),
    ]);
    vi.mocked(teachBackApi.evaluateTeachBackSession).mockResolvedValueOnce(good);
    vi.mocked(teachBackApi.completeTeachBackSession)
      .mockRejectedValueOnce(new Error("Completion unavailable"))
      .mockResolvedValueOnce(completed);
    vi.mocked(teachBackApi.startTeachBackSession).mockResolvedValueOnce(
      makeSession({ id: "tb_2" })
    );

    renderModal();

    const completeButton = await screen.findByRole("button", {
      name: "Mark teach-back complete",
    });
    expect(completeButton).toBeDisabled();

    const textarea = screen.getByLabelText("Revise your explanation");
    await user.clear(textarea);
    await user.type(textarea, "Revised explanation.");
    await user.click(screen.getByRole("button", { name: "Evaluate revision" }));

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Mark teach-back complete" })
      ).toBeEnabled();
    });

    await user.click(
      screen.getByRole("button", { name: "Mark teach-back complete" })
    );
    expect(await screen.findByText("Completion unavailable")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Teach-back completed")).toBeVisible();
    expect(
      screen.getByText(/This records evidence for your explanation only/i)
    ).toBeVisible();
    await user.click(
      screen.getByRole("button", { name: "Start another session" })
    );

    await waitFor(() => {
      expect(teachBackApi.startTeachBackSession).toHaveBeenCalledWith(
        "ws_1",
        "node_1"
      );
    });
    expect(await screen.findByLabelText("Your explanation")).toBeVisible();
  });

  it("explains read-only access without presenting dead write controls", async () => {
    const user = userEvent.setup();
    vi.mocked(teachBackApi.listTeachBackSessions).mockResolvedValue([]);

    const { unmount } = renderModal({ canEdit: false });
    expect(await screen.findByText("Read-only access")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Start teach-back" })
    ).not.toBeInTheDocument();
    unmount();

    vi.mocked(teachBackApi.startTeachBackSession).mockRejectedValueOnce(
      Object.assign(new Error("Viewer role does not have permission"), {
        status: 403,
      })
    );
    renderModal();
    await user.click(
      await screen.findByRole("button", { name: "Start teach-back" })
    );
    expect(await screen.findByText("Read-only access")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Start teach-back" })
    ).not.toBeInTheDocument();
  });
});
