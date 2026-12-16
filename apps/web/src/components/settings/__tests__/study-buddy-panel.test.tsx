import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StudyBuddyPanel } from "../StudyBuddyPanel";
import {
  acceptStudyBuddyInvite,
  addStudyBuddyNote,
  createStudyBuddyInvite,
  deleteStudyBuddyNote,
  getStudyBuddyState,
  revokeStudyBuddyPair,
  type StudyBuddyState,
} from "@/lib/studyBuddyApi";

vi.mock("@/lib/studyBuddyApi", () => ({
  getStudyBuddyState: vi.fn(),
  createStudyBuddyInvite: vi.fn(),
  acceptStudyBuddyInvite: vi.fn(),
  addStudyBuddyNote: vi.fn(),
  deleteStudyBuddyNote: vi.fn(),
  revokeStudyBuddyPair: vi.fn(),
}));

const emptyState: StudyBuddyState = { pair: null, signals: [], notes: [] };

const activeState: StudyBuddyState = {
  pair: {
    id: "buddy_1",
    status: "active",
    role: "requester",
    createdAt: "2026-12-15T10:00:00Z",
    acceptedAt: "2026-12-15T11:00:00Z",
  },
  signals: [
    {
      title: "Line control",
      status: "completed",
      sessionCount: 1,
      lastExploredAt: "2026-12-15T12:00:00Z",
      alsoInYourRoadmap: true,
    },
  ],
  notes: [
    {
      id: "note_1",
      body: "Keep going!",
      mine: true,
      createdAt: "2026-12-15T13:00:00Z",
    },
    {
      id: "note_2",
      body: "Thanks!",
      mine: false,
      createdAt: "2026-12-15T14:00:00Z",
    },
  ],
};

describe("StudyBuddyPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("creates an invite code and accepts a code to reveal anonymized signals", async () => {
    vi.mocked(getStudyBuddyState)
      .mockResolvedValueOnce(emptyState)
      .mockResolvedValue({
        pair: {
          id: "buddy_1",
          status: "pending",
          role: "requester",
          createdAt: "2026-12-15T10:00:00Z",
          acceptedAt: null,
        },
        signals: [],
        notes: [],
      });
    vi.mocked(createStudyBuddyInvite).mockResolvedValue({
      pairId: "buddy_1",
      inviteCode: "ABCD1234",
      status: "pending",
      expiresAt: "2026-12-22T10:00:00Z",
      createdAt: "2026-12-15T10:00:00Z",
    });
    vi.mocked(acceptStudyBuddyInvite).mockResolvedValue(activeState);

    render(<StudyBuddyPanel workspaceId="ws-1" />);

    fireEvent.click(
      await screen.findByRole("button", { name: "Create invite code" }),
    );
    expect(await screen.findByTestId("study-buddy-invite-code")).toHaveTextContent(
      "ABCD1234",
    );
    expect(
      screen.getByRole("button", { name: "Copy invite code" }),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Study buddy invite code"), {
      target: { value: "abcd1234" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Accept invite" }));

    await waitFor(() =>
      expect(acceptStudyBuddyInvite).toHaveBeenCalledWith("ABCD1234", "ws-1"),
    );
    expect(
      await screen.findByRole("heading", {
        name: "Your study buddy explored this too",
      }),
    ).toBeVisible();
    expect(screen.getByTestId("buddy-signal")).toHaveTextContent("Line control");
    expect(screen.getByTestId("buddy-signal")).toHaveTextContent("Completed");
    expect(screen.getByTestId("buddy-signal")).toHaveTextContent("1 session");
    expect(screen.getByTestId("buddy-signal")).toHaveTextContent(
      "Also in your roadmap",
    );
  });

  it("adds and deletes own notes and unpairs after confirmation", async () => {
    vi.mocked(getStudyBuddyState).mockResolvedValue(activeState);
    vi.mocked(addStudyBuddyNote).mockResolvedValue({
      id: "note_3",
      body: "New note",
      mine: true,
      createdAt: "2026-12-15T15:00:00Z",
    });
    vi.mocked(deleteStudyBuddyNote).mockResolvedValue(null);
    vi.mocked(revokeStudyBuddyPair).mockResolvedValue(null);

    render(<StudyBuddyPanel workspaceId="ws-1" />);

    expect(await screen.findByText("Keep going!")).toBeVisible();
    expect(screen.getByText("Thanks!")).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Delete note" })).toHaveLength(1);

    fireEvent.change(screen.getByLabelText("Note for your study buddy"), {
      target: { value: "New note" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send note" }));
    await waitFor(() =>
      expect(addStudyBuddyNote).toHaveBeenCalledWith("buddy_1", "New note"),
    );
    expect(await screen.findByText("New note")).toBeVisible();
    expect(screen.getAllByRole("button", { name: "Delete note" })).toHaveLength(2);

    fireEvent.click(screen.getAllByRole("button", { name: "Delete note" })[0]);
    await waitFor(() =>
      expect(deleteStudyBuddyNote).toHaveBeenCalledWith("buddy_1", "note_1"),
    );
    await waitFor(() =>
      expect(screen.queryByText("Keep going!")).not.toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "Unpair study buddy" }));
    expect(await screen.findByText("Unpair study buddy?")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Unpair" }));
    await waitFor(() => expect(revokeStudyBuddyPair).toHaveBeenCalledWith("buddy_1"));
    expect(
      await screen.findByRole("heading", { name: "Invite a study buddy" }),
    ).toBeVisible();
  });

  it("shows an honest no-workspace state without loading", () => {
    render(<StudyBuddyPanel workspaceId={null} />);
    expect(
      screen.getByText("Open a workspace to pair with a study buddy."),
    ).toBeVisible();
    expect(getStudyBuddyState).not.toHaveBeenCalled();
  });

  it("offers retry when loading fails", async () => {
    vi.mocked(getStudyBuddyState)
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce(emptyState);
    render(<StudyBuddyPanel workspaceId="ws-1" />);
    expect(await screen.findByTestId("study-buddy-error")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      await screen.findByRole("heading", { name: "Invite a study buddy" }),
    ).toBeVisible();
  });
});
