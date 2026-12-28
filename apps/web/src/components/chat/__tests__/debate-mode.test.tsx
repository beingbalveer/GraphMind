import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { DebateSession } from "@graphmind/shared";
import { DebateDrawer } from "../DebateDrawer";
import { ChatMessage } from "../ChatMessage";
import * as debateApi from "@/lib/debateApi";
import { expectNoA11yViolations } from "@/test/a11y";

vi.mock("@/lib/debateApi", () => ({
  listDebateSessions: vi.fn(),
  getDebateSession: vi.fn(),
  startDebateSession: vi.fn(),
  submitDebateTurn: vi.fn(),
  summarizeDebateSession: vi.fn(),
  exitDebateSession: vi.fn(),
}));

function makeSession(overrides: Partial<DebateSession> = {}): DebateSession {
  return {
    id: "ds_1",
    workspaceId: "ws_1",
    nodeId: "node_1",
    topic: "Remote work vs office presence for software teams.",
    status: "active",
    learnerSide: null,
    viewpoints: [
      {
        side: "a",
        title: "Remote work strengthens focus",
        thesis: "Remote work gives deep-work time.",
        keyArguments: ["Fewer interruptions", "Flexible blocks"],
      },
      {
        side: "b",
        title: "Office presence strengthens teams",
        thesis: "Shared spaces improve coordination.",
        keyArguments: ["Faster feedback", "Stronger cohesion"],
      },
    ],
    openingPrompt: "Which side do you want to argue?",
    summary: null,
    turns: [],
    createdAt: "2026-12-15T00:00:00.000Z",
    updatedAt: "2026-12-15T00:00:00.000Z",
    closedAt: null,
    ...overrides,
  };
}

function renderDrawer(
  props: Partial<React.ComponentProps<typeof DebateDrawer>> = {}
) {
  return render(
    <DebateDrawer
      isOpen={true}
      onClose={vi.fn()}
      workspaceId="ws_1"
      nodeId="node_1"
      sourcePreview="Remote work vs office presence"
      {...props}
    />
  );
}

describe("DebateDrawer", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(debateApi.listDebateSessions).mockResolvedValue([]);
  });

  it("recovers from load errors, starts a debate, validates side selection, and submits a turn", async () => {
    const user = userEvent.setup();
    vi.mocked(debateApi.listDebateSessions)
      .mockRejectedValueOnce(new Error("Network unavailable"))
      .mockResolvedValueOnce([]);
    const active = makeSession();
    vi.mocked(debateApi.startDebateSession).mockResolvedValueOnce(active);
    const afterTurn = makeSession({
      learnerSide: "a",
      turns: [
        {
          id: "dt_1",
          sessionId: "ds_1",
          turnIndex: 0,
          speaker: "learner",
          content: "My first argument for remote work.",
          createdAt: "2026-12-15T00:01:00.000Z",
        },
        {
          id: "dt_2",
          sessionId: "ds_1",
          turnIndex: 1,
          speaker: "opponent",
          content:
            "Steelman: Offices create fast feedback loops.\n\nRebuttal prompt: How do juniors learn remotely?",
          createdAt: "2026-12-15T00:01:01.000Z",
        },
      ],
    });
    vi.mocked(debateApi.submitDebateTurn).mockResolvedValueOnce(afterTurn);

    renderDrawer();

    expect(await screen.findByText("Network unavailable")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      await screen.findByRole("button", { name: "Start debate" })
    ).toBeVisible();
    expect(
      screen.getByText(/argumentation practice, not a mastery claim/i)
    ).toBeVisible();
    await expectNoA11yViolations(document.body);

    await user.click(screen.getByRole("button", { name: "Start debate" }));
    expect(
      await screen.findByText("Two opposing viewpoints")
    ).toBeVisible();
    expect(screen.getByText("Remote work strengthens focus")).toBeVisible();
    expect(screen.getByText("Office presence strengthens teams")).toBeVisible();
    expect(
      screen.getByText(/does not declare a winner or claim topic or concept mastery/i)
    ).toBeVisible();
    await expectNoA11yViolations(document.body);

    const textarea = screen.getByLabelText("Your argument");
    await user.type(textarea, "  My first argument for remote work.  ");
    await user.click(screen.getByRole("button", { name: "Submit argument" }));
    expect(
      await screen.findByText(
        "Choose the side you want to argue before submitting."
      )
    ).toBeVisible();
    expect(debateApi.submitDebateTurn).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Argue Side A" }));
    expect(
      screen.getByRole("button", { name: "Argue Side A" })
    ).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "Submit argument" }));

    await waitFor(() => {
      expect(debateApi.submitDebateTurn).toHaveBeenCalledWith("ws_1", "ds_1", {
        content: "My first argument for remote work.",
        side: "a",
      });
    });
    expect(screen.getByText("Arguing Side A")).toBeVisible();
    const transcript = screen.getByRole("region", {
      name: "Debate transcript",
    });
    expect(within(transcript).getByText("You")).toBeVisible();
    expect(within(transcript).getByText("Opponent steelman")).toBeVisible();
    expect(
      within(transcript).getByText(
        /Steelman: Offices create fast feedback loops/
      )
    ).toBeVisible();
    expect(within(transcript).getByText(/Rebuttal prompt: How do juniors/)).toBeVisible();
    await expectNoA11yViolations(document.body);
  });

  it("resumes an active conversation, summarizes it, and preserves the transcript", async () => {
    const user = userEvent.setup();
    const resumed = makeSession({
      learnerSide: "a",
      turns: [
        {
          id: "dt_1",
          sessionId: "ds_1",
          turnIndex: 0,
          speaker: "learner",
          content: "Earlier argument.",
          createdAt: "2026-12-15T00:01:00.000Z",
        },
        {
          id: "dt_2",
          sessionId: "ds_1",
          turnIndex: 1,
          speaker: "opponent",
          content: "Steelman: Earlier counterpoint.",
          createdAt: "2026-12-15T00:01:01.000Z",
        },
      ],
    });
    const afterRebuttal = makeSession({
      ...resumed,
      turns: [
        ...resumed.turns,
        {
          id: "dt_3",
          sessionId: "ds_1",
          turnIndex: 2,
          speaker: "learner",
          content: "My rebuttal about mentoring.",
          createdAt: "2026-12-15T00:02:00.000Z",
        },
        {
          id: "dt_4",
          sessionId: "ds_1",
          turnIndex: 3,
          speaker: "opponent",
          content: "Steelman: Mentoring can be structured remotely.",
          createdAt: "2026-12-15T00:02:01.000Z",
        },
      ],
    });
    const summarized = makeSession({
      ...afterRebuttal,
      status: "summarized",
      summary:
        "Summary of both sides. Unresolved question: how much office time helps onboarding?",
      closedAt: "2026-12-15T00:03:00.000Z",
    });
    vi.mocked(debateApi.listDebateSessions).mockResolvedValueOnce([resumed]);
    vi.mocked(debateApi.submitDebateTurn).mockResolvedValueOnce(afterRebuttal);
    vi.mocked(debateApi.summarizeDebateSession).mockResolvedValueOnce(
      summarized
    );

    renderDrawer();

    const textarea = await screen.findByLabelText("Your rebuttal (Side A)");
    expect(textarea).toBeVisible();
    await user.type(textarea, "My rebuttal about mentoring.");
    await user.click(screen.getByRole("button", { name: "Send rebuttal" }));
    await waitFor(() => {
      expect(debateApi.submitDebateTurn).toHaveBeenCalledWith("ws_1", "ds_1", {
        content: "My rebuttal about mentoring.",
      });
    });

    await user.click(
      screen.getByRole("button", { name: "Summarize debate" })
    );
    expect(await screen.findByText("Debate summarized")).toBeVisible();
    expect(
      screen.getByText(/Unresolved question: how much office time/)
    ).toBeVisible();
    expect(
      screen.getByText(/Argumentation practice does not mark any topic/)
    ).toBeVisible();
    expect(screen.getByText("Earlier argument.")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Summarize debate" })
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Start a new debate" })
    ).toBeVisible();
    await expectNoA11yViolations(document.body);
  });

  it("exits without a provider call, preserves the transcript, and is idempotent in UI", async () => {
    const user = userEvent.setup();
    const active = makeSession({
      learnerSide: "b",
      turns: [
        {
          id: "dt_1",
          sessionId: "ds_1",
          turnIndex: 0,
          speaker: "learner",
          content: "Office argument.",
          createdAt: "2026-12-15T00:01:00.000Z",
        },
      ],
    });
    const exited = makeSession({
      ...active,
      status: "exited",
      closedAt: "2026-12-15T00:02:00.000Z",
    });
    vi.mocked(debateApi.listDebateSessions).mockResolvedValueOnce([active]);
    vi.mocked(debateApi.exitDebateSession).mockResolvedValueOnce(exited);

    renderDrawer();

    await user.click(await screen.findByRole("button", { name: "Exit debate" }));
    await waitFor(() => {
      expect(debateApi.exitDebateSession).toHaveBeenCalledWith("ws_1", "ds_1");
    });
    expect(await screen.findByText("Debate exited")).toBeVisible();
    expect(screen.getByText("Office argument.")).toBeVisible();
    expect(debateApi.summarizeDebateSession).not.toHaveBeenCalled();
  });

  it("shows honest provider errors, preserves the argument, and retries", async () => {
    const user = userEvent.setup();
    const active = makeSession();
    const afterTurn = makeSession({
      learnerSide: "a",
      turns: [
        {
          id: "dt_1",
          sessionId: "ds_1",
          turnIndex: 0,
          speaker: "learner",
          content: "Retried argument.",
          createdAt: "2026-12-15T00:01:00.000Z",
        },
        {
          id: "dt_2",
          sessionId: "ds_1",
          turnIndex: 1,
          speaker: "opponent",
          content: "Steelman: Retried counterpoint.",
          createdAt: "2026-12-15T00:01:01.000Z",
        },
      ],
    });
    vi.mocked(debateApi.listDebateSessions).mockResolvedValueOnce([active]);
    vi.mocked(debateApi.submitDebateTurn)
      .mockRejectedValueOnce(
        Object.assign(
          new Error(
            "AI provider is not configured. Add a server-side API key for the default provider and try again."
          ),
          { status: 503 }
        )
      )
      .mockResolvedValueOnce(afterTurn);

    renderDrawer();

    await user.click(await screen.findByRole("button", { name: "Argue Side A" }));
    const textarea = screen.getByLabelText("Your argument");
    await user.type(textarea, "Retried argument.");
    await user.click(screen.getByRole("button", { name: "Submit argument" }));

    expect(
      await screen.findByText(/AI provider is not configured/)
    ).toBeVisible();
    expect(textarea).toHaveValue("Retried argument.");
    await expectNoA11yViolations(document.body);

    await user.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(debateApi.submitDebateTurn).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText("Steelman: Retried counterpoint.")).toBeVisible();
  });

  it("shows retry for summarize errors and preserves the transcript", async () => {
    const user = userEvent.setup();
    const active = makeSession({ learnerSide: "a" });
    const summarized = makeSession({
      ...active,
      status: "summarized",
      summary: "Retried summary.",
      closedAt: "2026-12-15T00:03:00.000Z",
    });
    vi.mocked(debateApi.listDebateSessions).mockResolvedValueOnce([active]);
    vi.mocked(debateApi.summarizeDebateSession)
      .mockRejectedValueOnce(new Error("Summary unavailable"))
      .mockResolvedValueOnce(summarized);

    renderDrawer();

    await user.click(
      await screen.findByRole("button", { name: "Summarize debate" })
    );
    expect(await screen.findByText("Summary unavailable")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Debate summarized")).toBeVisible();
    expect(screen.getByText("Retried summary.")).toBeVisible();
    expect(debateApi.summarizeDebateSession).toHaveBeenCalledTimes(2);
  });

  it("explains read-only access without presenting dead write controls", async () => {
    vi.mocked(debateApi.listDebateSessions).mockResolvedValueOnce([
      makeSession({ learnerSide: "a" }),
    ]);

    const { unmount } = renderDrawer({ canEdit: false });

    expect(await screen.findByText("Read-only access")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Submit argument" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Summarize debate" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Exit debate" })
    ).not.toBeInTheDocument();
    unmount();

    vi.mocked(debateApi.listDebateSessions).mockResolvedValueOnce([]);
    renderDrawer({ canEdit: false });
    expect(
      await screen.findByText(/You have view-only access/)
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Start debate" })
    ).not.toBeInTheDocument();
  });

  it("opens the debate drawer from the assistant message action row", async () => {
    const user = userEvent.setup();
    vi.mocked(debateApi.listDebateSessions).mockResolvedValueOnce([]);
    render(
      <ChatMessage
        message={{
          id: "assistant-debate-1",
          parentId: "user-1",
          childrenIds: [],
          role: "assistant",
          content: "Remote work improves focus for deep tasks.",
          createdAt: "2026-12-15T00:00:00.000Z",
        }}
        workspaceId="ws_1"
      />
    );

    await user.click(screen.getByRole("button", { name: "Debate this" }));

    await waitFor(() => {
      expect(debateApi.listDebateSessions).toHaveBeenCalledWith(
        "ws_1",
        "assistant-debate-1",
        expect.anything()
      );
    });
    expect(
      await screen.findByRole("button", { name: "Start debate" })
    ).toBeVisible();
  });
});
