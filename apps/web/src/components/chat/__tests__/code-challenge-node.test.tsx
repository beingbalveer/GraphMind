import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatMessage } from "@/components/chat/ChatMessage";
import * as challengeApi from "@/lib/challengeApi";
import type { CodeChallenge } from "@/lib/challengeApi";

vi.mock("@/lib/challengeApi", () => ({
  generateCodeChallenge: vi.fn(),
  getCodeChallenge: vi.fn(),
  submitChallengeCode: vi.fn(),
}));

const WORKSPACE_ID = "ws-challenge-node";
const CONFIG = {
  provider: "openai",
  model: "gpt-test",
  apiKey: "sk-chat-key",
  baseUrl: "https://api.example.test/v1",
};

const assistantNode = {
  id: "node-lesson",
  parentId: "node-user",
  childrenIds: [],
  role: "assistant" as const,
  content: "Closures capture variables from the enclosing lexical scope.",
  createdAt: "2026-12-15T00:01:00.000Z",
};

const createdChallenge: CodeChallenge = {
  id: "chal_created",
  workspaceId: WORKSPACE_ID,
  nodeId: "node-challenge",
  sourceNodeId: assistantNode.id,
  problemStatement: "Write a make_counter closure.",
  starterCode: "def make_counter():\n    pass",
  language: "python",
  createdAt: "2026-12-15T00:02:00.000Z",
  updatedAt: "2026-12-15T00:02:00.000Z",
  latestSubmission: null,
};

describe("code challenge chat integration", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(challengeApi.generateCodeChallenge).mockResolvedValue(createdChallenge);
    vi.mocked(challengeApi.getCodeChallenge).mockResolvedValue(createdChallenge);
    vi.mocked(challengeApi.submitChallengeCode).mockResolvedValue({
      id: "sub_1",
      challengeId: createdChallenge.id,
      code: "def make_counter():\n    count = 0",
      reviewStatus: "unavailable",
      review: null,
      reviewError: "AI code review is currently unavailable.",
      createdAt: "2026-12-15T00:03:00.000Z",
    });
  });

  it("creates a code challenge from an assistant node with the provider config", async () => {
    const user = userEvent.setup();
    const onChallengeCreated = vi.fn();
    render(
      <ChatMessage
        message={assistantNode}
        workspaceId={WORKSPACE_ID}
        challengeGenerationConfig={CONFIG}
        onChallengeCreated={onChallengeCreated}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Create a code challenge" }));

    await waitFor(() => {
      expect(challengeApi.generateCodeChallenge).toHaveBeenCalledWith(
        WORKSPACE_ID,
        assistantNode.id,
        expect.objectContaining(CONFIG),
      );
    });
    expect(onChallengeCreated).toHaveBeenCalledWith(createdChallenge);
  });

  it("renders a challenge node as the amber challenge card without normal response actions", async () => {
    render(
      <ChatMessage
        message={{
          ...assistantNode,
          id: "node-challenge",
          parentId: assistantNode.id,
          content: createdChallenge.problemStatement,
          metadata: {
            nodeType: "challenge",
            challengeId: createdChallenge.id,
            language: "python",
          },
        }}
        workspaceId={WORKSPACE_ID}
        challengeGenerationConfig={CONFIG}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("code-challenge-card")).toBeInTheDocument();
    });
    expect(screen.getByText(createdChallenge.problemStatement)).toBeInTheDocument();
    expect(screen.getByText("Code challenge")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create a code challenge" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Generate or review flashcards" })).not.toBeInTheDocument();
    expect(challengeApi.generateCodeChallenge).not.toHaveBeenCalled();
  });

  it("surfaces a failed challenge creation honestly on the source node", async () => {
    const user = userEvent.setup();
    vi.mocked(challengeApi.generateCodeChallenge).mockRejectedValue(
      new Error("Code challenge generation is unavailable because no AI provider is configured."),
    );
    render(
      <ChatMessage
        message={assistantNode}
        workspaceId={WORKSPACE_ID}
        onChallengeCreated={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Create a code challenge" }));
    await waitFor(() => {
      expect(screen.getByText("Could not create code challenge")).toBeInTheDocument();
    });
    expect(screen.getByText(/no AI provider is configured/i)).toBeInTheDocument();
  });
});
