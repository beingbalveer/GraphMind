import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ConversationTree } from "@graphmind/shared";
import type { CanvasItem } from "@/lib/canvas/types";

vi.mock("../../canvas/CanvasSurface", () => ({
  CanvasSurface: ({
    graph,
    renderItem,
  }: {
    graph: { items: CanvasItem[] };
    renderItem: (item: CanvasItem) => React.ReactNode;
  }) => (
    <div data-testid="canvas-surface">
      {graph.items.map((item) => (
        <div key={item.id}>{renderItem(item)}</div>
      ))}
    </div>
  ),
}));

vi.mock("@/lib/canvasApi", () => ({
  readCanvasLayout: vi.fn(async () => ({ layout: null, revision: 0 })),
  writeCanvasLayout: vi.fn(async (_w, _c, _k, revision, layout) => ({
    layout,
    revision: revision + 1,
  })),
}));

vi.mock("@/lib/workspaceApi", () => ({
  getWorkspaceMastery: vi.fn(async () => null),
  getWorkspaceTimeline: vi.fn(async () => null),
}));

vi.mock("@/lib/weeklyReportApi", () => ({
  getWeeklyReport: vi.fn(async () => null),
  dismissWeeklyReport: vi.fn(),
  applyWeeklyReportItemAction: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

import { GraphCanvas } from "../../canvas/GraphCanvas";

const tree: ConversationTree = {
  id: "tree-1",
  rootNodeId: "r",
  activeNodeId: "a",
  createdAt: "",
  updatedAt: "",
  nodes: {
    r: {
      id: "r",
      parentId: null,
      childrenIds: ["a"],
      role: "user",
      content: "Explain closures",
      createdAt: "",
    },
    a: {
      id: "a",
      parentId: "r",
      childrenIds: [],
      role: "assistant",
      content: "A closure captures lexical bindings.",
      createdAt: "",
    },
  },
};

describe("GraphCanvas review badges", () => {
  it("shows the Review badge when any message node in a canvas card is at risk", async () => {
    render(
      <GraphCanvas
        tree={tree}
        workspaceId="ws-1"
        reviewNodeIds={new Set(["a"])}
        onSelectNode={vi.fn()}
      />
    );
    await waitFor(() =>
      expect(screen.getByTestId("canvas-surface")).toBeVisible()
    );
    expect(screen.getByTestId("review-badge")).toHaveTextContent("Review");
  });

  it("does not show a Review badge when no message node is at risk", async () => {
    render(
      <GraphCanvas
        tree={tree}
        workspaceId="ws-1"
        reviewNodeIds={new Set(["other-node"])}
        onSelectNode={vi.fn()}
      />
    );
    await waitFor(() =>
      expect(screen.getByTestId("canvas-surface")).toBeVisible()
    );
    expect(screen.queryByTestId("review-badge")).not.toBeInTheDocument();
  });
});
