import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ConversationTree, WorkspaceMasterySummary } from "@graphmind/shared";
import { GraphCanvas } from "../GraphCanvas";
import * as canvasApi from "@/lib/canvasApi";
import * as workspaceApi from "@/lib/workspaceApi";

const camera = vi.hoisted(() => ({
  fitView: vi.fn(),
  zoomIn: vi.fn(),
  zoomOut: vi.fn(),
  setViewport: vi.fn(),
  setCenter: vi.fn(),
  getZoom: () => 0.9,
  getNodes: () => [],
  zoomTo: vi.fn(),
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

vi.mock("@xyflow/react", async () => {
  const real = await vi.importActual<typeof import("@xyflow/react")>("@xyflow/react");
  return {
    ...real,
    ReactFlowProvider: ({ children }: { children: React.ReactNode }) => children,
    useViewport: () => ({ x: 0, y: 0, zoom: 0.9 }),
    useNodesInitialized: () => true,
    useReactFlow: () => camera,
    Handle: () => null,
    Background: () => null,
    Controls: () => null,
    MiniMap: ({
      nodeColor,
    }: {
      nodeColor?: string | ((node: { id: string }) => string);
    }) => (
      <div
        data-testid="minimap"
        data-color-r={
          typeof nodeColor === "function" ? nodeColor({ id: "segment:r" }) : nodeColor ?? ""
        }
        data-color-x={
          typeof nodeColor === "function" ? nodeColor({ id: "segment:x" }) : nodeColor ?? ""
        }
        data-color-y={
          typeof nodeColor === "function" ? nodeColor({ id: "segment:y" }) : nodeColor ?? ""
        }
      />
    ),
    ReactFlow: ({
      nodes,
      nodeTypes,
      edges,
      children,
    }: {
      nodes: Array<{ id: string; data: unknown; position: { x: number; y: number }; type: string }>;
      edges: Array<{ id: string; data?: { dimmed?: boolean } }>;
      nodeTypes: Record<string, React.ComponentType<{ data: unknown }>>;
      children: React.ReactNode;
    }) => (
      <div data-testid="react-flow">
        {nodes.map((node) => {
          const Component = nodeTypes[node.type];
          return (
            <div key={node.id} data-testid={node.id}>
              <Component data={node.data} />
            </div>
          );
        })}
        {edges.map((edge) => (
          <span
            key={edge.id}
            data-testid={`edge:${edge.id}`}
            data-dimmed={edge.data?.dimmed ? "true" : "false"}
          />
        ))}
        {children}
      </div>
    ),
  };
});

const tree: ConversationTree = {
  id: "tree-1",
  rootNodeId: "r",
  activeNodeId: "a",
  createdAt: "2026-12-15T00:00:00Z",
  updatedAt: "2026-12-15T00:00:00Z",
  nodes: {
    r: {
      id: "r",
      parentId: null,
      childrenIds: ["a"],
      role: "user",
      content: "What is WAL?",
      createdAt: "2026-12-15T00:00:00Z",
    },
    a: {
      id: "a",
      parentId: "r",
      childrenIds: ["x", "y"],
      role: "assistant",
      content: "Write-Ahead Logging keeps changes durable before data pages are written.",
      createdAt: "2026-12-15T00:01:00Z",
    },
    x: {
      id: "x",
      parentId: "a",
      childrenIds: [],
      role: "user",
      content: "Explain durability",
      highlightedContext: "Branch X",
      createdAt: "2026-12-15T00:03:00Z",
    },
    y: {
      id: "y",
      parentId: "a",
      childrenIds: [],
      role: "user",
      content: "Explain recovery",
      highlightedContext: "Branch Y",
      createdAt: "2026-12-15T00:04:00Z",
    },
  },
};

function masteryFixture(): WorkspaceMasterySummary {
  const base = {
    workspaceId: "w",
    confidenceScore: 0.8,
    timesQuizzed: 1,
    timesCorrect: 1,
    createdAt: "2026-12-15T00:00:00Z",
    updatedAt: "2026-12-15T00:00:00Z",
  };
  return {
    workspaceId: "w",
    totalConcepts: 2,
    overallScore: 0.8,
    distribution: { unexplored: 0, explored: 1, quizzed: 0, mastered: 1, stale: 0 },
    topMastered: [],
    needingReview: [],
    concepts: [
      { ...base, id: "c1", name: "WAL durability", masteryLevel: "mastered", nodeIds: ["a"] },
      { ...base, id: "c2", name: "Durability", masteryLevel: "explored", nodeIds: ["x"] },
    ],
  };
}

function openCanvasOption(label: string) {
  fireEvent.pointerDown(screen.getByRole("button", { name: "Canvas options" }), {
    button: 0,
    ctrlKey: false,
    pointerType: "mouse",
  });
  fireEvent.click(screen.getByRole("menuitem", { name: label }));
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(canvasApi.readCanvasLayout).mockResolvedValue({ layout: null, revision: 0 });
  vi.mocked(canvasApi.writeCanvasLayout).mockImplementation(
    async (_w, _c, _k, revision, layout) => ({ layout, revision: revision + 1 }),
  );
  vi.mocked(workspaceApi.getWorkspaceMastery).mockResolvedValue(null);
  vi.mocked(workspaceApi.getWorkspaceTimeline).mockResolvedValue(null);
});

describe("canvas collapse, focus mode and smart minimap", () => {
  it("collapses a subtree into a summary count, expands back, and persists state", async () => {
    const onSelect = vi.fn();
    render(
      <GraphCanvas tree={tree} workspaceId="w" chatId="r" onSelectNode={onSelect} />,
    );

    expect(await screen.findByRole("button", { name: "Branch X" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Branch Y" })).toBeVisible();
    const collapse = screen.getByRole("button", { name: "Collapse Main Conversation" });
    expect(collapse).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(collapse);

    expect(screen.queryByRole("button", { name: "Branch X" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Branch Y" })).not.toBeInTheDocument();
    expect(screen.getByText("+2 hidden")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Expand Main Conversation" }),
    ).toHaveAttribute("aria-expanded", "false");
    expect(onSelect).not.toHaveBeenCalled();

    await waitFor(
      () =>
        expect(canvasApi.writeCanvasLayout).toHaveBeenCalledWith(
          "w",
          "r",
          "conversation",
          expect.any(Number),
          expect.objectContaining({ collapsedNodeIds: ["segment:r"] }),
        ),
      { timeout: 3000 },
    );

    fireEvent.click(screen.getByRole("button", { name: "Expand Main Conversation" }));
    expect(screen.getByRole("button", { name: "Branch X" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Branch Y" })).toBeVisible();
    expect(screen.queryByText("+2 hidden")).not.toBeInTheDocument();
  });

  it("dims non-selected branches in focus mode and persists focus state", async () => {
    const focusedTree = { ...tree, activeNodeId: "x" };
    render(
      <GraphCanvas tree={focusedTree} workspaceId="w" chatId="r" onSelectNode={vi.fn()} />,
    );
    const branchX = await screen.findByRole("button", { name: "Branch X" });
    const branchY = screen.getByRole("button", { name: "Branch Y" });
    expect(branchY).not.toHaveAttribute("data-dimmed", "true");

    openCanvasOption("Focus selected branch");

    expect(screen.getByRole("button", { name: "Branch X" })).not.toHaveAttribute(
      "data-dimmed",
      "true",
    );
    expect(screen.getByRole("button", { name: "Branch Y" })).toHaveAttribute(
      "data-dimmed",
      "true",
    );
    expect(screen.getByTestId("edge:segment:r->segment:y")).toHaveAttribute(
      "data-dimmed",
      "true",
    );
    expect(screen.getByTestId("edge:segment:r->segment:x")).toHaveAttribute(
      "data-dimmed",
      "false",
    );
    expect(branchX).toBeVisible();

    await waitFor(
      () =>
        expect(canvasApi.writeCanvasLayout).toHaveBeenCalledWith(
          "w",
          "r",
          "conversation",
          expect.any(Number),
          expect.objectContaining({ focusMode: true, focusNodeId: "segment:x" }),
        ),
      { timeout: 3000 },
    );

    openCanvasOption("Exit focus mode");
    expect(screen.getByRole("button", { name: "Branch Y" })).not.toHaveAttribute(
      "data-dimmed",
      "true",
    );
  });

  it("reloads mastery and colors the smart minimap by explored and ghost zones", async () => {
    vi.mocked(workspaceApi.getWorkspaceMastery).mockResolvedValue(masteryFixture());
    render(
      <GraphCanvas tree={tree} workspaceId="w" chatId="r" onSelectNode={vi.fn()} />,
    );
    await screen.findByRole("button", { name: "Branch X" });
    expect(workspaceApi.getWorkspaceMastery).not.toHaveBeenCalled();

    openCanvasOption("Show minimap");

    await waitFor(() => expect(workspaceApi.getWorkspaceMastery).toHaveBeenCalledWith("w"));
    const minimap = await screen.findByTestId("minimap");
    await waitFor(() =>
      expect(minimap).toHaveAttribute("data-color-r", "var(--canvas-minimap-mastered)"),
    );
    expect(minimap).toHaveAttribute("data-color-x", "var(--canvas-minimap-explored)");
    expect(minimap).toHaveAttribute("data-color-y", "var(--canvas-minimap-ghost)");

    const legend = screen.getByRole("group", { name: "Minimap legend" });
    expect(legend).toHaveTextContent("Mastered");
    expect(legend).toHaveTextContent("Explored");
    expect(legend).toHaveTextContent("Unexplored or stale");
  });
});
