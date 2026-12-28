import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";

vi.mock("@/lib/quizApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/quizApi")>();
  return {
    ...actual,
    generateQuickQuiz: vi.fn(),
    getQuickQuiz: vi.fn(),
    submitQuickQuiz: vi.fn(),
  };
});

import * as quizApi from "@/lib/quizApi";
import { QuickQuizSurface } from "../QuickQuizSurface";

const inProgressSession: quizApi.QuizSession = {
  id: "quiz-1",
  workspaceId: "ws-1",
  nodeId: "node-1",
  concept: "PostgreSQL Durability",
  status: "in_progress",
  totalQuestions: 4,
  correctCount: 0,
  score: 0,
  createdAt: "2026-12-15T00:00:00.000Z",
  updatedAt: "2026-12-15T00:00:00.000Z",
  completedAt: null,
  questions: [
    {
      id: "q1",
      format: "multiple_choice",
      question: "Which mechanism guarantees durable writes in PostgreSQL?",
      options: [
        { id: "A", text: "Write-Ahead Logging (WAL)" },
        { id: "B", text: "Browser local storage" },
      ],
      concept: "PostgreSQL Durability",
    },
    {
      id: "q2",
      format: "true_false",
      question: "True or false: checkpoints help bound recovery time.",
      options: [
        { id: "true", text: "True" },
        { id: "false", text: "False" },
      ],
      concept: "PostgreSQL Durability",
    },
    {
      id: "q3",
      format: "fill_in_blank",
      question: "Fill in the blank: changes are logged to the _____ first.",
      options: [],
      concept: "PostgreSQL Durability",
    },
    {
      id: "q4",
      format: "open_ended",
      question: "Explain what crash recovery replays.",
      options: [],
      concept: "PostgreSQL Durability",
    },
  ],
  results: null,
};

const completedSession: quizApi.QuizSession = {
  ...inProgressSession,
  status: "completed",
  correctCount: 3,
  score: 0.75,
  completedAt: "2026-12-15T00:05:00.000Z",
  results: [
    {
      questionId: "q1",
      question: inProgressSession.questions[0].question,
      format: "multiple_choice",
      concept: "PostgreSQL Durability",
      userAnswer: "A",
      isCorrect: true,
      correctAnswer: "A",
      explanation: "WAL records changes before data pages are updated.",
      feedback: null,
    },
    {
      questionId: "q2",
      question: inProgressSession.questions[1].question,
      format: "true_false",
      concept: "PostgreSQL Durability",
      userAnswer: "true",
      isCorrect: true,
      correctAnswer: "true",
      explanation: "Checkpoints limit replay work.",
      feedback: null,
    },
    {
      questionId: "q3",
      question: inProgressSession.questions[2].question,
      format: "fill_in_blank",
      concept: "PostgreSQL Durability",
      userAnswer: "WAL",
      isCorrect: true,
      correctAnswer: "WAL",
      explanation: "WAL stands for Write-Ahead Logging.",
      feedback: null,
    },
    {
      questionId: "q4",
      question: inProgressSession.questions[3].question,
      format: "open_ended",
      concept: "PostgreSQL Durability",
      userAnswer: "Something vague",
      isCorrect: false,
      correctAnswer: "Crash recovery replays WAL records to restore a consistent state.",
      explanation: "Recovery re-applies logged changes.",
      feedback: "Your explanation is missing key ideas from the source.",
    },
  ],
};

async function answerAllQuestions(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByText(/Which mechanism guarantees durable writes/);
  await user.click(screen.getByRole("button", { name: /Write-Ahead Logging/ }));
  await user.click(screen.getByRole("button", { name: "Next question" }));

  await screen.findByText(/checkpoints help bound recovery time/);
  await user.click(screen.getByRole("button", { name: "True" }));
  await user.click(screen.getByRole("button", { name: "Next question" }));

  await screen.findByText(/changes are logged to the/);
  await user.type(screen.getByLabelText("Your answer"), "WAL");
  await user.click(screen.getByRole("button", { name: "Next question" }));

  await screen.findByText(/Explain what crash recovery replays/);
  await user.type(
    screen.getByLabelText("Your explanation"),
    "It replays WAL records to restore a consistent state."
  );
}

describe("QuickQuizSurface", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("generates a mixed-format quiz, submits answers, shows results, and dispatches mastery event", async () => {
    const user = userEvent.setup();
    vi.mocked(quizApi.generateQuickQuiz).mockResolvedValue(inProgressSession);
    vi.mocked(quizApi.submitQuickQuiz).mockResolvedValue(completedSession);
    const listener = vi.fn();
    window.addEventListener("concept-mastery-updated", listener);

    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    expect(screen.getByTestId("quick-quiz-loading")).toBeInTheDocument();
    expect(await screen.findByText("Question 1 of 4")).toBeVisible();
    expect(screen.getByText("Multiple choice")).toBeVisible();
    expect(
      screen.getByRole("progressbar", { name: "Quiz progress" })
    ).toHaveAttribute("aria-valuenow", "1");

    await answerAllQuestions(user);
    await user.click(screen.getByRole("button", { name: "Submit quiz" }));

    await waitFor(() => {
      expect(quizApi.submitQuickQuiz).toHaveBeenCalledWith("ws-1", "quiz-1", {
        answers: [
          { questionId: "q1", answer: "A" },
          { questionId: "q2", answer: "true" },
          { questionId: "q3", answer: "WAL" },
          {
            questionId: "q4",
            answer: "It replays WAL records to restore a consistent state.",
          },
        ],
      });
    });

    expect(await screen.findByText("Score: 75%")).toBeVisible();
    expect(screen.getByText("3 of 4 correct")).toBeVisible();
    expect(
      screen.getByText(/Crash recovery replays WAL records to restore a consistent state\./)
    ).toBeInTheDocument();
    expect(listener).toHaveBeenCalled();
    const event = listener.mock.calls[0][0] as CustomEvent;
    expect(event.detail).toMatchObject({
      workspaceId: "ws-1",
      nodeId: "node-1",
      quizId: "quiz-1",
      concept: "PostgreSQL Durability",
      score: 0.75,
    });

    window.removeEventListener("concept-mastery-updated", listener);
  });

  it("supports keyboard selection and focus flow", async () => {
    const user = userEvent.setup();
    vi.mocked(quizApi.generateQuickQuiz).mockResolvedValue(inProgressSession);
    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    const option = await screen.findByRole("button", {
      name: /Write-Ahead Logging/,
    });
    await waitFor(() => expect(option).toHaveFocus());
    await user.keyboard("{Enter}");
    expect(option).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "Next question" }));
    expect(await screen.findByText("Question 2 of 4")).toBeVisible();
  });

  it("recovers from generation errors with a retry button", async () => {
    const user = userEvent.setup();
    vi.mocked(quizApi.generateQuickQuiz)
      .mockRejectedValueOnce(new Error("Provider unavailable"))
      .mockResolvedValueOnce(inProgressSession);
    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    expect(await screen.findByText("Could not generate quiz")).toBeVisible();
    expect(screen.getByRole("alert")).toHaveTextContent("Provider unavailable");
    await user.click(screen.getByRole("button", { name: /Retry/ }));
    expect(
      await screen.findByText(/Which mechanism guarantees durable writes/)
    ).toBeVisible();
    expect(quizApi.generateQuickQuiz).toHaveBeenCalledTimes(2);
  });

  it("keeps the quiz UI mounted with a loading state while submitting", async () => {
    const user = userEvent.setup();
    vi.mocked(quizApi.generateQuickQuiz).mockResolvedValue(inProgressSession);
    let resolveSubmit: (value: quizApi.QuizSession) => void = () => undefined;
    vi.mocked(quizApi.submitQuickQuiz).mockImplementation(
      () =>
        new Promise<quizApi.QuizSession>((resolve) => {
          resolveSubmit = resolve;
        })
    );
    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    await answerAllQuestions(user);
    await user.click(screen.getByRole("button", { name: "Submit quiz" }));

    expect(await screen.findByTestId("quick-quiz-submitting")).toBeVisible();
    expect(screen.getByTestId("quick-quiz-submitting")).toHaveTextContent(
      "Grading your answers…"
    );
    expect(screen.getByText(/Explain what crash recovery replays/)).toBeVisible();
    expect(screen.getByLabelText("Your explanation")).toBeDisabled();
    expect(screen.getByRole("button", { name: /Submit quiz/ })).toBeDisabled();

    resolveSubmit(completedSession);
    expect(await screen.findByText("Score: 75%")).toBeVisible();
  });

  it("shows option text instead of option ids for multiple-choice results", async () => {
    window.localStorage.setItem("graphmind_quick_quiz_ws-1_node-1", "quiz-completed");
    vi.mocked(quizApi.getQuickQuiz).mockResolvedValue({
      ...completedSession,
      results: [
        {
          ...completedSession.results![0],
          userAnswer: "B",
          isCorrect: false,
          correctAnswer: "A",
        },
      ],
    });
    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    expect(await screen.findByText("Correct answer:")).toBeInTheDocument();
    expect(screen.getByText(/Write-Ahead Logging \(WAL\)/)).toBeVisible();
    expect(screen.getByText(/Browser local storage/)).toBeVisible();
    expect(screen.queryByText(/Correct answer: A/)).not.toBeInTheDocument();
    window.localStorage.clear();
  });

  it("keeps answers and allows retrying a failed submit", async () => {
    const user = userEvent.setup();
    vi.mocked(quizApi.generateQuickQuiz).mockResolvedValue(inProgressSession);
    vi.mocked(quizApi.submitQuickQuiz)
      .mockRejectedValueOnce(new Error("Network lost"))
      .mockResolvedValueOnce(completedSession);
    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    await answerAllQuestions(user);
    await user.click(screen.getByRole("button", { name: "Submit quiz" }));

    expect(await screen.findByText("Could not submit quiz")).toBeVisible();
    expect(screen.getByRole("alert")).toHaveTextContent("Network lost");
    expect(screen.getByLabelText("Your explanation")).toHaveValue(
      "It replays WAL records to restore a consistent state."
    );

    await user.click(screen.getByRole("button", { name: "Retry submit" }));
    expect(await screen.findByText("Score: 75%")).toBeVisible();
    expect(quizApi.submitQuickQuiz).toHaveBeenCalledTimes(2);
  });

  it("resumes an in-progress quiz from storage without regenerating", async () => {
    window.localStorage.setItem("graphmind_quick_quiz_ws-1_node-1", "quiz-existing");
    vi.mocked(quizApi.getQuickQuiz).mockResolvedValue({
      ...inProgressSession,
      id: "quiz-existing",
    });
    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    expect(
      await screen.findByText(/Which mechanism guarantees durable writes/)
    ).toBeVisible();
    expect(quizApi.getQuickQuiz).toHaveBeenCalledWith("ws-1", "quiz-existing");
    expect(quizApi.generateQuickQuiz).not.toHaveBeenCalled();
  });

  it("shows an empty state when no questions are returned", async () => {
    vi.mocked(quizApi.generateQuickQuiz).mockResolvedValue({
      ...inProgressSession,
      questions: [],
      totalQuestions: 0,
    });
    render(<QuickQuizSurface workspaceId="ws-1" nodeId="node-1" />);

    expect(await screen.findByText("No quiz questions available")).toBeVisible();
    expect(screen.getByRole("button", { name: /Try again/ })).toBeVisible();
  });

  it("renders inside the shared Drawer when opened from chat or side-peek", async () => {
    const onClose = vi.fn();
    vi.mocked(quizApi.generateQuickQuiz).mockResolvedValue(inProgressSession);
    render(
      <QuickQuizSurface
        workspaceId="ws-1"
        nodeId="node-1"
        isOpen
        onClose={onClose}
      />
    );

    expect(await screen.findByRole("dialog", { name: "Quick quiz" })).toBeVisible();
    expect(
      await screen.findByText(/Which mechanism guarantees durable writes/)
    ).toBeVisible();
    await userEvent.setup().click(screen.getByRole("button", { name: "Close drawer" }));
    expect(onClose).toHaveBeenCalled();
  });
});
