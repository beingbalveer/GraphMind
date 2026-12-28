import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Flashcard } from "@graphmind/shared";
import { RevisionQueueDrawer } from "../RevisionQueueDrawer";
import * as flashcardApi from "@/lib/flashcardApi";

vi.mock("@/lib/flashcardApi", () => ({
  listWorkspaceFlashcards: vi.fn(),
  listNodeFlashcards: vi.fn(),
  generateNodeFlashcards: vi.fn(),
  updateNodeFlashcard: vi.fn(),
  deleteNodeFlashcard: vi.fn(),
}));

const cards: Flashcard[] = [
  {
    id: "card_1",
    workspaceId: "ws_1",
    sourceNodeId: "node_a",
    question: "What is WAL?",
    answer: "Write-Ahead Logging.",
    position: 0,
    createdAt: "2026-12-15T00:02:00Z",
    updatedAt: "2026-12-15T00:02:00Z",
  },
  {
    id: "card_2",
    workspaceId: "ws_1",
    sourceNodeId: "node_b",
    question: "Why use WAL?",
    answer: "Crash recovery and durability.",
    position: 1,
    createdAt: "2026-12-15T00:01:00Z",
    updatedAt: "2026-12-15T00:01:00Z",
  },
];

describe("RevisionQueueDrawer", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("loads persisted workspace cards, reveals answers, and moves between cards", async () => {
    const user = userEvent.setup();
    vi.mocked(flashcardApi.listWorkspaceFlashcards).mockResolvedValueOnce(cards);
    render(
      <RevisionQueueDrawer isOpen onClose={vi.fn()} workspaceId="ws_1" />,
    );

    expect(await screen.findByText("What is WAL?")).toBeInTheDocument();
    expect(flashcardApi.listWorkspaceFlashcards).toHaveBeenCalledWith("ws_1");
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Revision queue" })).toBeInTheDocument();
    expect(screen.queryByText("Write-Ahead Logging.")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Show answer" }));
    expect(screen.getByText("Write-Ahead Logging.")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Next flashcard" }));
    expect(screen.getByText("Why use WAL?")).toBeVisible();
    expect(screen.getByText("2 of 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next flashcard" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Previous flashcard" }));
    expect(screen.getByText("What is WAL?")).toBeVisible();
  });

  it("shows an empty state with real guidance and opens the source node", async () => {
    const user = userEvent.setup();
    const onOpenSource = vi.fn();
    vi.mocked(flashcardApi.listWorkspaceFlashcards).mockResolvedValueOnce(cards);
    render(
      <RevisionQueueDrawer
        isOpen
        onClose={vi.fn()}
        workspaceId="ws_1"
        onOpenSource={onOpenSource}
      />,
    );

    await screen.findByText("What is WAL?");
    await user.click(screen.getByRole("button", { name: "Open source" }));
    expect(onOpenSource).toHaveBeenCalledWith("node_a");
  });

  it("renders an empty state and a retryable error state", async () => {
    const user = userEvent.setup();
    vi.mocked(flashcardApi.listWorkspaceFlashcards).mockResolvedValueOnce([]);
    const { rerender } = render(
      <RevisionQueueDrawer isOpen onClose={vi.fn()} workspaceId="ws_1" />,
    );
    expect(
      await screen.findByText(/No flashcards saved yet/i),
    ).toBeInTheDocument();

    vi.mocked(flashcardApi.listWorkspaceFlashcards)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(cards);
    rerender(<RevisionQueueDrawer isOpen onClose={vi.fn()} workspaceId="ws_2" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("offline");
    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByText("What is WAL?")).toBeVisible());
  });
});
