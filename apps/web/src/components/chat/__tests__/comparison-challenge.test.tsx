import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMocks = vi.hoisted(() => ({
  getNodeAnalogies: vi.fn(),
  generateNodeAnalogies: vi.fn(),
  voteAnalogy: vi.fn(),
  clearAnalogyVote: vi.fn(),
  listComparisons: vi.fn(),
  generateComparison: vi.fn(),
  submitComparisonAttempt: vi.fn(),
  getComparison: vi.fn(),
}));

vi.mock("@/lib/learningModesApi", () => apiMocks);

const snapshotMock = vi.hoisted(() => vi.fn());
vi.mock("@/lib/workspaceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workspaceApi")>();
  return { ...actual, fetchGraphSnapshot: snapshotMock };
});

import { ChatMessage } from "../ChatMessage";

const assistantNode = {
  id: "assistant-cmp-1",
  parentId: "user-1",
  childrenIds: [],
  role: "assistant" as const,
  content: "WAL logs changes before data pages for durability.",
  createdAt: "2026-12-15T00:00:00.000Z",
};

const secondNode = {
  id: "assistant-cmp-2",
  parentId: null,
  childrenIds: [],
  role: "assistant" as const,
  content: "MVCC keeps row versions for concurrent snapshots.",
  createdAt: "2026-12-15T00:00:00.000Z",
};

const tree = {
  id: "tree-1",
  rootNodeId: assistantNode.id,
  activeNodeId: assistantNode.id,
  nodes: {
    [assistantNode.id]: { ...assistantNode, metadata: {} },
    [secondNode.id]: { ...secondNode, metadata: {} },
  },
  createdAt: "2026-12-15T00:00:00.000Z",
  updatedAt: "2026-12-15T00:00:00.000Z",
};

const comparison = {
  id: "cmp_1",
  workspaceId: "ws-1",
  nodeAId: assistantNode.id,
  nodeBId: secondNode.id,
  conceptA: "WAL",
  conceptB: "MVCC",
  summary: "Durability vs concurrency.",
  dimensions: [
    { label: "Primary goal", conceptA: "Durability", conceptB: "Concurrency" },
    { label: "Writes", conceptA: "Append log", conceptB: "Versioned rows" },
  ],
  exercises: [
    { id: "ex_1", prompt: "Writes go to the ____ first.", hint: "Three letters." },
    { id: "ex_2", prompt: "____ keeps multiple versions.", hint: null },
  ],
  createdAt: "2026-12-15T00:00:00.000Z",
  latestAttempt: null,
};

const gradedAttempt = {
  id: "cma_1",
  comparisonId: "cmp_1",
  clientAttemptId: "attempt-0001",
  attemptNumber: 1,
  answers: { ex_1: "wal", ex_2: "no" },
  results: [
    {
      exerciseId: "ex_1",
      submitted: "wal",
      correct: true,
      correctAnswers: ["WAL"],
      explanation: "WAL is written first.",
    },
    {
      exerciseId: "ex_2",
      submitted: "no",
      correct: false,
      correctAnswers: ["MVCC"],
      explanation: "MVCC keeps versions.",
    },
  ],
  correctCount: 1,
  totalCount: 2,
  createdAt: "2026-12-15T00:00:00.000Z",
};

describe("Concept Comparison Challenge", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    snapshotMock.mockResolvedValue({ nodes: [] });
    apiMocks.listComparisons.mockResolvedValue([]);
    apiMocks.generateComparison.mockResolvedValue(comparison);
    apiMocks.submitComparisonAttempt.mockResolvedValue(gradedAttempt);
    apiMocks.getNodeAnalogies.mockResolvedValue({ nodeId: "", analogies: [] });
  });

  it("selects a second concept, renders the comparison table, and grades fill-in-the-blanks", async () => {
    const user = userEvent.setup();
    render(
      <ChatMessage message={assistantNode} tree={tree} workspaceId="ws-1" />
    );

    await user.click(
      screen.getByRole("button", { name: "Compare with another concept" })
    );
    const secondOption = await screen.findByRole("button", {
      name: /MVCC keeps row versions/,
    });
    await user.click(secondOption);
    expect(secondOption).toHaveAttribute("aria-pressed", "true");

    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Compare these" })
      ).toBeEnabled()
    );
    await user.click(screen.getByRole("button", { name: "Compare these" }));

    expect(await screen.findByRole("table", { name: "Concept comparison" })).toBeVisible();
    expect(screen.getByText("WAL vs MVCC")).toBeVisible();
    expect(screen.getByText("Durability")).toBeVisible();
    expect(screen.getByText("Concurrency")).toBeVisible();
    expect(apiMocks.generateComparison).toHaveBeenCalledWith("ws-1", {
      nodeAId: assistantNode.id,
      nodeBId: secondNode.id,
    });

    const input1 = screen.getByLabelText(/Writes go to the ____ first/);
    const input2 = screen.getByLabelText(/____ keeps multiple versions/);
    await user.type(input1, "wal");
    await user.type(input2, "no");
    await user.click(screen.getByRole("button", { name: "Submit answers" }));

    await waitFor(() =>
      expect(apiMocks.submitComparisonAttempt).toHaveBeenCalledWith(
        "ws-1",
        "cmp_1",
        expect.objectContaining({
          answers: { ex_1: "wal", ex_2: "no" },
          attemptId: expect.any(String),
        })
      )
    );
    expect(await screen.findByText("Attempt 1 submitted: 1 / 2 correct.")).toBeVisible();
    expect(screen.getByText("Accepted answers: WAL")).toBeVisible();
    expect(screen.getByText("WAL is written first.")).toBeVisible();
    expect(screen.getByText("Accepted answers: MVCC")).toBeVisible();
  });

  it("loads a persisted comparison with its latest attempt when reopened", async () => {
    const user = userEvent.setup();
    apiMocks.listComparisons.mockResolvedValue([
      { ...comparison, latestAttempt: gradedAttempt },
    ]);
    render(
      <ChatMessage message={assistantNode} tree={tree} workspaceId="ws-1" />
    );

    await user.click(
      screen.getByRole("button", { name: "Compare with another concept" })
    );
    await user.click(
      await screen.findByRole("button", { name: /MVCC keeps row versions/ })
    );

    expect(await screen.findByRole("table", { name: "Concept comparison" })).toBeVisible();
    expect(
      await screen.findByText(/Showing attempt 1: 1 \/ 2 correct\./)
    ).toBeVisible();
    expect(screen.getByLabelText(/Writes go to the ____ first/)).toHaveValue("wal");
    expect(screen.getByText("MVCC keeps versions.")).toBeVisible();
  });
});
