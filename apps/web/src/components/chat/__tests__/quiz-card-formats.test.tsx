import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { QuizCard } from "../QuizCard";
import * as workspaceApi from "@/lib/workspaceApi";

vi.mock("@/lib/workspaceApi", () => ({
  createWorkspaceConcept: vi.fn(),
  updateWorkspaceConcept: vi.fn(),
}));

describe("QuizCard extended formats", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(workspaceApi.createWorkspaceConcept).mockResolvedValue({
      id: "concept-1",
      workspaceId: "ws-1",
      name: "Durability",
      masteryLevel: "explored",
      confidenceScore: 0,
      timesQuizzed: 0,
      timesCorrect: 0,
      lastReviewedAt: null,
      createdAt: "2026-12-15T00:00:00.000Z",
      updatedAt: "2026-12-15T00:00:00.000Z",
    });
    vi.mocked(workspaceApi.updateWorkspaceConcept).mockResolvedValue({
      id: "concept-1",
      workspaceId: "ws-1",
      name: "Durability",
      masteryLevel: "quizzed",
      confidenceScore: 1,
      timesQuizzed: 1,
      timesCorrect: 1,
      lastReviewedAt: null,
      createdAt: "2026-12-15T00:00:00.000Z",
      updatedAt: "2026-12-15T00:00:00.000Z",
    });
  });

  it("renders and grades true/false questions", async () => {
    const user = userEvent.setup();
    const quizJson = JSON.stringify({
      concept: "Durability",
      format: "true_false",
      question: "True or false: WAL must be flushed before pages are written.",
      answer: "true",
      explanation: "Write-ahead logging writes the log first.",
    });
    render(<QuizCard rawCode={quizJson} workspaceId="ws-1" />);

    expect(screen.getByText("True or false: WAL must be flushed before pages are written.")).toBeVisible();
    await user.click(screen.getByRole("button", { name: /True/ }));
    expect(screen.getByText("Correct! Great retention.")).toBeVisible();
    await waitFor(() => {
      expect(workspaceApi.updateWorkspaceConcept).toHaveBeenCalledWith("ws-1", "concept-1", {
        quizResult: true,
      });
    });
  });

  it("renders fill-in-the-blank input, validates answers, supports retry, and records mastery once", async () => {
    const user = userEvent.setup();
    const quizJson = JSON.stringify({
      concept: "Durability",
      format: "fill_in_blank",
      question: "Changes are appended to the _____ before data pages.",
      answer: "WAL",
      explanation: "Write-ahead logging precedes page writes.",
    });
    render(<QuizCard rawCode={quizJson} workspaceId="ws-1" />);

    const input = screen.getByLabelText("Fill in the blank answer");
    await user.type(input, "shadow copy");
    await user.click(screen.getByRole("button", { name: "Check answer" }));
    expect(screen.getByText("Review explanation:")).toBeVisible();
    expect(screen.getByText(/Model answer:/)).toBeVisible();
    await waitFor(() => {
      expect(workspaceApi.updateWorkspaceConcept).toHaveBeenCalledWith("ws-1", "concept-1", {
        quizResult: false,
      });
    });

    await user.click(screen.getByRole("button", { name: "Try again" }));
    const retryInput = screen.getByLabelText("Fill in the blank answer");
    await user.type(retryInput, "wal");
    await user.click(screen.getByRole("button", { name: "Check answer" }));
    expect(screen.getByText("Correct! Great retention.")).toBeVisible();
    expect(workspaceApi.updateWorkspaceConcept).toHaveBeenCalledTimes(1);
  });

  it("renders open-ended textarea with local grading feedback and model answer", async () => {
    const user = userEvent.setup();
    const quizJson = JSON.stringify({
      concept: "Durability",
      format: "open_ended",
      question: "Explain how crash recovery restores consistency.",
      answer: "Crash recovery replays WAL records to restore a consistent state.",
      explanation: "Recovery re-applies logged changes.",
    });
    render(<QuizCard rawCode={quizJson} workspaceId="ws-1" />);

    const textarea = screen.getByLabelText("Open-ended answer");
    await user.type(
      textarea,
      "Something about replays WAL records to restore a consistent state."
    );
    await user.click(screen.getByRole("button", { name: "Submit answer" }));
    expect(screen.getByText("Correct! Great retention.")).toBeVisible();
    expect(screen.getByText(/AI-graded feedback:/)).toBeVisible();
  });
});
