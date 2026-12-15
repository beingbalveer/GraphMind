import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi } from "vitest";
import { CanvasCard } from "../CanvasCard";
import type { CanvasItem } from "@/lib/canvas/types";

it("keeps a long title accessible and selects the real message using Enter", async () => {
  const title =
    "An existing conversation with a long title\nand meaningful context";
  const item: CanvasItem = {
    id: "segment:r",
    kind: "conversation",
    title,
    summary: "Preview",
    itemIds: ["r", "a"],
    selectionId: "a",
    lane: "spine",
    parentId: null,
    originId: null,
    order: 0,
  };
  const onSelect = vi.fn();
  render(
    <CanvasCard item={item} selected streaming={false} onSelect={onSelect} />,
  );
  const card = screen.getByRole("button", { name: title.replace(/\s+/g, " ") });
  expect(card).toHaveAttribute("aria-pressed", "true");
  // React Flow excludes every descendant of .nodrag from its drag gesture.
  expect(card.closest(".nodrag")).toBeNull();
  card.focus();
  await userEvent.keyboard("{Enter}");
  expect(onSelect).toHaveBeenCalledWith("a");
});

it("shows annotation indicators on conversation canvas cards", () => {
  const item: CanvasItem = {
    id: "segment:a",
    kind: "conversation",
    title: "Conversation with notes",
    summary: "Preview",
    itemIds: ["a"],
    selectionId: "a",
    lane: "spine",
    parentId: null,
    originId: null,
    order: 0,
  };
  render(
    <CanvasCard
      item={item}
      selected={false}
      streaming={false}
      onSelect={vi.fn()}
      annotations={[
        {
          id: "ann-1",
          workspaceId: "ws-1",
          nodeId: "a",
          userId: "user-1",
          type: "confusion",
          content: "Still unclear",
          createdAt: "2026-12-15T00:00:00Z",
          updatedAt: "2026-12-15T00:00:00Z",
        },
      ]}
    />,
  );
  expect(
    screen.getByRole("status", { name: "1 annotation: 1 confusion flag" }),
  ).toBeVisible();
});

it("keeps compact roadmap boxes readable and exposes detail without filling the canvas with prose", () => {
  const item: CanvasItem = {
    id: "topic",
    kind: "topic",
    title: "Context engineering",
    summary: "Manage the context window and memory",
    metaLabel: "Further learning",
    itemIds: ["topic"],
    selectionId: "topic",
    lane: "side",
    parentId: "phase",
    originId: "phase",
    order: 1,
  };
  render(
    <CanvasCard
      item={item}
      compact
      selected={false}
      streaming={false}
      onSelect={vi.fn()}
    />,
  );
  const card = screen.getByRole("button", { name: "Context engineering" });
  expect(card).toHaveAttribute("aria-description", item.summary);
  expect(card).toHaveClass("h-16");
  expect(card).toHaveTextContent("Further learning");
  expect(screen.queryByText(item.summary!)).not.toBeInTheDocument();
});

it("renders challenge cards with a distinct amber label and code icon, not colour alone", () => {
  const item: CanvasItem = {
    id: "challenge:c",
    kind: "challenge",
    title: "Write a function that adds two numbers.",
    summary: "Write a function that adds two numbers.",
    metaLabel: "python",
    itemIds: ["c"],
    selectionId: "c",
    lane: "side",
    parentId: "segment:r",
    originId: "b",
    order: 1,
    threadId: "c",
  };
  const onSelect = vi.fn();
  const { container } = render(
    <CanvasCard item={item} selected={false} streaming={false} onSelect={onSelect} />,
  );
  const card = screen.getByRole("button", {
    name: "Code challenge: Write a function that adds two numbers.",
  });
  expect(card).toHaveClass("bg-challenge-bg", "border-challenge-border");
  expect(card).toHaveTextContent("Code challenge · python");
  expect(container.querySelector("svg")).toBeInTheDocument();
  card.click();
  expect(onSelect).toHaveBeenCalledWith("c");
});
