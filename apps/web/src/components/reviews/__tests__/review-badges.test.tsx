import React from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ChatSidebar } from "@/components/chat/ChatSidebar";
import { CanvasCard } from "@/components/canvas/CanvasCard";
import { RoadmapWorkspace } from "@/components/roadmap/RoadmapWorkspace";
import { curriculumFixture } from "@/components/roadmap/__tests__/fixtures";
import type { CanvasItem } from "@/lib/canvas/types";

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: {
      id: "u-1",
      email: "tester@graphmind.app",
      fullName: "Test User",
      provider: "google",
    },
    logout: vi.fn(),
  }),
}));

const item: CanvasItem = {
  id: "segment:r",
  kind: "conversation",
  title: "Closures in JavaScript",
  summary: "Lexical bindings",
  itemIds: ["r", "a"],
  selectionId: "a",
  lane: "spine",
  parentId: null,
  originId: null,
  order: 0,
};

describe("ReviewBadge surfaces", () => {
  it("shows the Review Today count in the sidebar and marks it active", () => {
    const onOpenReview = vi.fn();
    render(
      <ChatSidebar
        isOpen={true}
        onToggle={vi.fn()}
        chats={[]}
        activeChatId={null}
        onSelectChat={vi.fn()}
        onDeleteChat={vi.fn()}
        onRenameChat={vi.fn().mockResolvedValue(undefined)}
        onOpenReview={onOpenReview}
        isReviewActive={true}
        reviewDueCount={3}
      />
    );
    const reviewButton = screen.getByRole("button", { name: "Review Today" });
    expect(reviewButton).toHaveAttribute("aria-current", "page");
    expect(within(reviewButton).getByText("3")).toBeVisible();
    fireEvent.click(reviewButton);
    expect(onOpenReview).toHaveBeenCalledOnce();
  });

  it("renders a subtle Review badge on canvas cards when requested", () => {
    const { rerender } = render(
      <CanvasCard
        item={item}
        selected={false}
        streaming={false}
        onSelect={vi.fn()}
        reviewRequired
      />
    );
    expect(screen.getByTestId("review-badge")).toHaveTextContent("Review");

    rerender(
      <CanvasCard
        item={item}
        selected={false}
        streaming={false}
        onSelect={vi.fn()}
      />
    );
    expect(screen.queryByTestId("review-badge")).not.toBeInTheDocument();
  });

  it("renders the Review badge on at-risk roadmap lesson rows", () => {
    render(
      <RoadmapWorkspace
        view={curriculumFixture()}
        mode="page"
        onOpenTopic={vi.fn()}
        atRiskTopicIds={new Set(["chosen"])}
      />
    );
    const row = screen.getByRole("button", { name: "Open chosen" });
    expect(within(row).getByTestId("review-badge")).toHaveTextContent("Review");
    expect(screen.getAllByTestId("review-badge")).toHaveLength(1);
  });
});
