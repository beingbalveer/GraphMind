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

import { ChatMessage } from "../ChatMessage";

const assistantNode = {
  id: "assistant-analogy-1",
  parentId: "user-1",
  childrenIds: [],
  role: "assistant" as const,
  content: "A database index speeds up lookups at the cost of extra writes.",
  createdAt: "2026-12-15T00:00:00.000Z",
};

const analogySet = {
  nodeId: assistantNode.id,
  generationId: "ana_gen_1",
  analogies: [
    {
      id: "anl_1",
      background: "Cooking",
      title: "Recipe index",
      text: "An index is like a cookbook index.",
      explanation: "You jump straight to the page.",
      vote: null,
    },
    {
      id: "anl_2",
      background: "Sports",
      title: "Player roster",
      text: "An index is like a sorted team roster.",
      explanation: null,
      vote: null,
    },
  ],
  createdAt: "2026-12-15T00:00:00.000Z",
};

describe("Analogy Builder", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.getNodeAnalogies.mockResolvedValue({
      nodeId: assistantNode.id,
      generationId: null,
      analogies: [],
    });
    apiMocks.generateNodeAnalogies.mockResolvedValue(analogySet);
    apiMocks.voteAnalogy.mockImplementation(
      async (_ws: string, _node: string, itemId: string, vote: string) => ({
        ...analogySet,
        analogies: analogySet.analogies.map((item) =>
          item.id === itemId ? { ...item, vote } : item
        ),
      })
    );
    apiMocks.clearAnalogyVote.mockResolvedValue(undefined);
  });

  it("loads persisted analogies, generates when empty, and persists votes", async () => {
    const user = userEvent.setup();
    render(<ChatMessage message={assistantNode} workspaceId="ws-1" />);

    await user.click(screen.getByRole("button", { name: "Explain with an analogy" }));
    expect(await screen.findByText("No analogies yet")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Generate analogies" }));
    await waitFor(() =>
      expect(apiMocks.generateNodeAnalogies).toHaveBeenCalledWith(
        "ws-1",
        assistantNode.id,
        {}
      )
    );
    expect(await screen.findByText("Recipe index")).toBeVisible();
    expect(screen.getByText("Player roster")).toBeVisible();

    const resonated = screen.getByRole("button", {
      name: "Resonated with Recipe index",
    });
    expect(resonated).toHaveAttribute("aria-pressed", "false");
    await user.click(resonated);
    await waitFor(() =>
      expect(apiMocks.voteAnalogy).toHaveBeenCalledWith(
        "ws-1",
        assistantNode.id,
        "anl_1",
        "resonated"
      )
    );
    expect(
      await screen.findByRole("button", { name: "Resonated with Recipe index" })
    ).toHaveAttribute("aria-pressed", "true");

    await user.click(
      screen.getByRole("button", { name: "Resonated with Recipe index" })
    );
    await waitFor(() =>
      expect(apiMocks.clearAnalogyVote).toHaveBeenCalledWith(
        "ws-1",
        assistantNode.id,
        "anl_1"
      )
    );
  });

  it("shows persisted analogies immediately and surfaces generation errors", async () => {
    const user = userEvent.setup();
    apiMocks.getNodeAnalogies.mockResolvedValue(analogySet);
    apiMocks.generateNodeAnalogies.mockRejectedValueOnce(new Error("Provider key missing"));
    render(<ChatMessage message={assistantNode} workspaceId="ws-1" />);

    await user.click(screen.getByRole("button", { name: "Explain with an analogy" }));
    expect(await screen.findByText("Recipe index")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "New analogies" }));
    expect(await screen.findByText("Provider key missing")).toBeVisible();
    expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  });
});
