import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { DecayAlert } from "@graphmind/shared";
import { DecayNudge } from "../DecayNudge";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

const makeAlert = (overrides: Partial<DecayAlert> = {}): DecayAlert => ({
  nodeId: "node-1",
  chatId: "chat-1",
  excerpt: "Closures retain lexical bindings",
  minRetrievability: 0.55,
  daysSinceReview: 18.4,
  dueCards: 1,
  totalCards: 2,
  atRiskCards: 1,
  topicIds: ["topic-1"],
  flashcardIds: ["card-1"],
  isStale: true,
  belowThreshold: true,
  lastReviewAt: "2026-11-27T00:00:00Z",
  ...overrides,
});

describe("DecayNudge", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  it("shows a gentle nudge with a deep link to the source canvas node", () => {
    render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert()]}
        today="2026-12-15"
      />
    );
    expect(screen.getByTestId("decay-nudge")).toHaveTextContent(
      "Time for a quick review"
    );
    expect(screen.getByTestId("decay-nudge")).toHaveTextContent(
      "Closures retain lexical bindings"
    );
    expect(screen.getByTestId("decay-nudge")).toHaveTextContent("18 days");
    fireEvent.click(screen.getByRole("button", { name: "Review now" }));
    expect(push).toHaveBeenCalledWith(
      "/w/ws-1/chat/chat-1/canvas?node=node-1"
    );
  });

  it("falls back to the review queue when the chat root is unavailable", () => {
    render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert({ chatId: null })]}
        today="2026-12-15"
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Review now" }));
    expect(push).toHaveBeenCalledWith("/w/ws-1/review");
  });

  it("shows the additional alert count when multiple nodes are at risk", () => {
    render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert(), makeAlert({ nodeId: "node-2" })]}
        today="2026-12-15"
      />
    );
    expect(screen.getByTestId("decay-nudge")).toHaveTextContent("+1 more");
  });

  it("persists dismissal per workspace, day, and alert fingerprint", () => {
    const { unmount } = render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert()]}
        today="2026-12-15"
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByTestId("decay-nudge")).not.toBeInTheDocument();
    expect(
      window.localStorage.getItem(
        "graphmind_decay_nudge_dismissed_v1:ws-1:2026-12-15:node-1"
      )
    ).toBe("1");
    unmount();

    const second = render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert()]}
        today="2026-12-15"
      />
    );
    expect(screen.queryByTestId("decay-nudge")).not.toBeInTheDocument();
    second.unmount();

    render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert({ nodeId: "node-2" })]}
        today="2026-12-15"
      />
    );
    expect(screen.getByTestId("decay-nudge")).toBeVisible();
  });

  it("shows the nudge again on a later day", () => {
    const { unmount } = render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert()]}
        today="2026-12-15"
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    unmount();
    render(
      <DecayNudge
        workspaceId="ws-1"
        alerts={[makeAlert()]}
        today="2026-12-16"
      />
    );
    expect(screen.getByTestId("decay-nudge")).toBeVisible();
  });

  it("renders nothing without at-risk alerts", () => {
    const { container } = render(
      <DecayNudge workspaceId="ws-1" alerts={[]} today="2026-12-15" />
    );
    expect(container).toBeEmptyDOMElement();
  });
});
