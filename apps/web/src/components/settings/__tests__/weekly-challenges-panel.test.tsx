import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WeeklyChallengesPanel } from "../WeeklyChallengesPanel";
import {
  joinWeeklyChallenge,
  listWeeklyChallenges,
  type WeeklyChallengeView,
} from "@/lib/challengesApi";

vi.mock("@/lib/challengesApi", () => ({
  listWeeklyChallenges: vi.fn(),
  joinWeeklyChallenge: vi.fn(),
  getWeeklyChallenge: vi.fn(),
}));

const openChallenge: WeeklyChallengeView = {
  id: "challenge_1",
  weekKey: "2026-W51",
  title: "Drawing sprint",
  summary: "Finish two drawing topics this week.",
  starterTemplateId: "beginner-drawing",
  starterSnapshotVersion: "2026-12-15.1",
  targetCompletions: 2,
  startsAt: "2026-12-15T00:00:00Z",
  endsAt: "2026-12-21T23:59:59Z",
  windowStatus: "active",
  joined: false,
  completedCount: 0,
  completedAt: null,
  workspaceId: null,
  badge: null,
};

const joinedChallenge: WeeklyChallengeView = {
  ...openChallenge,
  joined: true,
  completedCount: 1,
  workspaceId: "ws-challenge",
};

const completedChallenge: WeeklyChallengeView = {
  ...openChallenge,
  joined: true,
  completedCount: 2,
  completedAt: "2026-12-16T08:00:00Z",
  workspaceId: "ws-challenge",
  badge: {
    key: "weekly-challenge:2026-W51",
    label: "Drawing sprint badge",
    earnedAt: "2026-12-16T08:00:00Z",
  },
};

describe("WeeklyChallengesPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("joins a challenge and shows persisted progress and the challenge roadmap", async () => {
    vi.mocked(listWeeklyChallenges).mockResolvedValue({ items: [openChallenge] });
    vi.mocked(joinWeeklyChallenge).mockResolvedValue(joinedChallenge);

    render(<WeeklyChallengesPanel workspaceId="ws-1" />);

    const card = await screen.findByTestId("weekly-challenge-challenge_1");
    expect(within(card).getByText("Drawing sprint")).toBeVisible();
    expect(within(card).getByText("Active")).toBeVisible();

    fireEvent.click(within(card).getByRole("button", { name: "Join challenge" }));
    await waitFor(() =>
      expect(joinWeeklyChallenge).toHaveBeenCalledWith("challenge_1", "ws-1"),
    );

    const progress = await screen.findByRole("progressbar", {
      name: "Challenge progress: Drawing sprint",
    });
    expect(progress).toHaveAttribute("aria-valuenow", "1");
    expect(progress).toHaveAttribute("aria-valuemax", "2");
    expect(screen.getByTestId("challenge-progress-text")).toHaveTextContent(
      "1 of 2 topics completed",
    );
    expect(
      screen.getByRole("link", { name: "Open challenge roadmap" }),
    ).toHaveAttribute("href", "/w/ws-challenge");
  });

  it("shows completion state and the persisted badge", async () => {
    vi.mocked(listWeeklyChallenges).mockResolvedValue({
      items: [completedChallenge],
    });
    render(<WeeklyChallengesPanel workspaceId="ws-1" />);

    expect(await screen.findByTestId("challenge-completed")).toHaveTextContent(
      "Challenge completed",
    );
    const badge = screen.getByTestId("challenge-badge");
    expect(badge).toHaveTextContent("Drawing sprint badge");
    expect(badge).toHaveTextContent(/earned/i);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "2");
    expect(
      screen.queryByRole("button", { name: "Join challenge" }),
    ).not.toBeInTheDocument();
  });

  it("shows honest empty, error, and no-workspace states", async () => {
    vi.mocked(listWeeklyChallenges)
      .mockResolvedValueOnce({ items: [] })
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce({ items: [] });

    const { unmount } = render(<WeeklyChallengesPanel workspaceId="ws-1" />);
    expect(await screen.findByTestId("weekly-challenges-empty")).toBeVisible();
    unmount();

    render(<WeeklyChallengesPanel workspaceId="ws-2" />);
    expect(await screen.findByTestId("weekly-challenges-error")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("weekly-challenges-empty")).toBeVisible();
  });

  it("does not load challenges without a workspace", () => {
    render(<WeeklyChallengesPanel workspaceId={null} />);
    expect(
      screen.getByText("Open a workspace to join weekly learning challenges."),
    ).toBeVisible();
    expect(listWeeklyChallenges).not.toHaveBeenCalled();
  });
});
