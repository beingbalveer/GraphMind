import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CodeChallengeCard } from "@/components/challenges/CodeChallengeCard";
import * as challengeApi from "@/lib/challengeApi";
import type { CodeChallenge, ChallengeSubmission } from "@/lib/challengeApi";

vi.mock("@/lib/challengeApi", () => ({
  getCodeChallenge: vi.fn(),
  submitChallengeCode: vi.fn(),
  generateCodeChallenge: vi.fn(),
}));

const WORKSPACE_ID = "ws-challenge";
const CHALLENGE_ID = "chal_1";
const CONFIG = {
  provider: "openai",
  model: "gpt-test",
  apiKey: "sk-test-key",
  baseUrl: "https://api.example.test/v1",
};

const baseChallenge: CodeChallenge = {
  id: CHALLENGE_ID,
  workspaceId: WORKSPACE_ID,
  nodeId: "node-challenge",
  sourceNodeId: "node-source",
  problemStatement: "Write a function that returns the square of a number.",
  starterCode: "def square(n):\n    pass",
  language: "python",
  createdAt: "2026-12-15T00:00:00.000Z",
  updatedAt: "2026-12-15T00:00:00.000Z",
  latestSubmission: null,
};

const completedSubmission: ChallengeSubmission = {
  id: "sub_1",
  challengeId: CHALLENGE_ID,
  code: "def square(n):\n    return n * n",
  reviewStatus: "completed",
  review: {
    summary: "Correct approach.",
    whatIsRight: ["Returns n * n."],
    whatIsWrong: ["Missing type hints."],
    nextSteps: ["Add type annotations."],
  },
  reviewError: null,
  createdAt: "2026-12-15T00:01:00.000Z",
};

describe("CodeChallengeCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(challengeApi.getCodeChallenge).mockResolvedValue(baseChallenge);
    vi.mocked(challengeApi.submitChallengeCode).mockResolvedValue(completedSubmission);
  });

  it("renders the persisted challenge, submits edited code, and shows the AI review", async () => {
    const user = userEvent.setup();
    render(
      <CodeChallengeCard
        workspaceId={WORKSPACE_ID}
        challengeId={CHALLENGE_ID}
        generationConfig={CONFIG}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(baseChallenge.problemStatement)).toBeInTheDocument();
    });
    expect(screen.getByText("Code challenge")).toBeInTheDocument();
    expect(screen.getByText("Python")).toBeInTheDocument();

    const editor = screen.getByLabelText("Your solution") as HTMLTextAreaElement;
    expect(editor.value).toBe(baseChallenge.starterCode);

    await user.clear(editor);
    await user.type(editor, "def square(n): return n * n");
    await user.click(screen.getByRole("button", { name: "Submit for review" }));

    await waitFor(() => {
      expect(challengeApi.submitChallengeCode).toHaveBeenCalledWith(
        WORKSPACE_ID,
        CHALLENGE_ID,
        expect.objectContaining({
          code: expect.stringContaining("return"),
          ...CONFIG,
        }),
      );
    });

    await waitFor(() => {
      expect(screen.getByText("AI code review")).toBeInTheDocument();
    });
    expect(screen.getByText("Correct approach.")).toBeInTheDocument();
    expect(screen.getByText("What is right")).toBeInTheDocument();
    expect(screen.getByText("Returns n * n.")).toBeInTheDocument();
    expect(screen.getByText("What is wrong")).toBeInTheDocument();
    expect(screen.getByText("Missing type hints.")).toBeInTheDocument();
    expect(screen.getByText("Next steps")).toBeInTheDocument();
    expect(screen.getByText("Add type annotations.")).toBeInTheDocument();
  });

  it("prefills the latest submission and shows the honest unavailable review state", async () => {
    const unavailable: ChallengeSubmission = {
      id: "sub_offline",
      challengeId: CHALLENGE_ID,
      code: "def square(n):\n    return 0",
      reviewStatus: "unavailable",
      review: null,
      reviewError:
        "AI code review is unavailable because no AI provider is configured. Your submission was saved.",
      createdAt: "2026-12-15T00:02:00.000Z",
    };
    vi.mocked(challengeApi.getCodeChallenge).mockResolvedValue({
      ...baseChallenge,
      latestSubmission: unavailable,
    });
    render(
      <CodeChallengeCard workspaceId={WORKSPACE_ID} challengeId={CHALLENGE_ID} />,
    );

    await waitFor(() => {
      expect(screen.getByText("AI review unavailable")).toBeInTheDocument();
    });
    expect(
      screen.getByText(/no AI provider is configured/i),
    ).toBeInTheDocument();
    const editor = screen.getByLabelText("Your solution") as HTMLTextAreaElement;
    expect(editor.value).toBe(unavailable.code);
    expect(screen.queryByText("AI code review")).not.toBeInTheDocument();
  });

  it("offers a read-only editor without submission controls for viewers", async () => {
    render(
      <CodeChallengeCard
        workspaceId={WORKSPACE_ID}
        challengeId={CHALLENGE_ID}
        canEdit={false}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(baseChallenge.problemStatement)).toBeInTheDocument();
    });
    const editor = screen.getByLabelText("Your solution") as HTMLTextAreaElement;
    expect(editor).toHaveAttribute("readonly");
    expect(screen.queryByRole("button", { name: "Submit for review" })).not.toBeInTheDocument();
    expect(screen.getByText(/view-only access/i)).toBeInTheDocument();
  });

  it("shows submission failures without hiding the persisted editor", async () => {
    const user = userEvent.setup();
    vi.mocked(challengeApi.submitChallengeCode).mockRejectedValue(
      new Error("Workspace not found or access denied."),
    );
    render(
      <CodeChallengeCard workspaceId={WORKSPACE_ID} challengeId={CHALLENGE_ID} />,
    );
    await waitFor(() => {
      expect(screen.getByText(baseChallenge.problemStatement)).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: "Submit for review" }));
    await waitFor(() => {
      expect(screen.getByText("Submission failed")).toBeInTheDocument();
    });
    expect(screen.getByText("Workspace not found or access denied.")).toBeInTheDocument();
    expect(screen.getByLabelText("Your solution")).toBeInTheDocument();
  });
});
