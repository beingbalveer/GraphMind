import React from "react";
import { readFileSync } from "node:fs";
import path from "node:path";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import type {
  ConversationTree,
  GapAnalysisResponse,
  NodeHeatmapEntry,
  WorkspaceMasteryHeatmap,
} from "@graphmind/shared";

import { GraphCanvas } from "../GraphCanvas";
import { KnowledgeSignalsPanel } from "../KnowledgeSignalsPanel";
import * as workspaceApi from "@/lib/workspaceApi";

vi.mock("@/lib/workspaceApi", () => ({
  getWorkspaceMastery: vi.fn(),
  getWorkspaceMasteryHeatmap: vi.fn(),
  getWorkspaceTimeline: vi.fn(),
  getWorkspaceKnowledgeGaps: vi.fn(),
  getNextTopicRecommendations: vi.fn(),
  adoptKnowledgeGap: vi.fn(),
}));

vi.mock("@/lib/canvasApi", () => ({
  readCanvasLayout: vi.fn(async () => ({ layout: null, revision: 0 })),
  writeCanvasLayout: vi.fn(async (_w, _c, _k, revision, layout) => ({
    layout,
    revision: revision + 1,
  })),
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
    useReactFlow: () => ({
      fitView: vi.fn(),
      zoomIn: vi.fn(),
      zoomOut: vi.fn(),
      zoomTo: vi.fn(),
      setCenter: vi.fn(),
      setViewport: vi.fn(),
      getZoom: () => 0.9,
      getNodes: () => [],
    }),
    Handle: () => null,
    Background: () => null,
    Controls: () => null,
    MiniMap: () => <div data-testid="minimap" />,
    ReactFlow: ({
      nodes,
      nodeTypes,
      children,
    }: {
      nodes: Array<{ id: string; type: string; data: unknown }>;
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
        {children}
      </div>
    ),
  };
});

function heatEntry(
  nodeId: string,
  overrides: Partial<NodeHeatmapEntry>
): NodeHeatmapEntry {
  return {
    nodeId,
    temperature: "cold",
    heatScore: 0.1,
    depth: "surface",
    questionsAsked: 1,
    branchCount: 0,
    conceptIds: [],
    conceptNames: [],
    masteryLevel: null,
    confidenceScore: 0,
    quizCompleted: false,
    quizAccuracy: null,
    spacedRepetitionPresent: false,
    spacedRepetitionPassed: false,
    lastInteractionAt: "2026-12-14T00:00:00Z",
    depthSignals: ["1 question in lineage"],
    heatRationale: "1 question in lineage, 0 branches, no linked concepts; Cold (10% heat)",
    ...overrides,
  };
}

function heatmapFixture(): WorkspaceMasteryHeatmap {
  return {
    workspaceId: "ws-1",
    generatedAt: "2026-12-15T00:00:00Z",
    stalenessDays: 14,
    nodes: {
      a: heatEntry("a", {
        temperature: "hot",
        heatScore: 0.82,
        depth: "mastered",
        questionsAsked: 5,
        branchCount: 2,
        quizCompleted: true,
        quizAccuracy: 1,
        spacedRepetitionPresent: true,
        spacedRepetitionPassed: true,
        conceptNames: ["Event Loops"],
        masteryLevel: "mastered",
        confidenceScore: 1,
        depthSignals: [
          "5 questions in lineage",
          "2 branches explored",
          "quiz completed (100% accuracy)",
          "spaced repetition passed",
        ],
        heatRationale:
          "5 questions in lineage, 2 branches, 1 linked concept, mastered at 100% confidence, fresh (last 3 days); Hot (82% heat)",
      }),
      b: heatEntry("b", {
        temperature: "cool",
        heatScore: 0.32,
        depth: "moderate",
        questionsAsked: 3,
        depthSignals: ["3 questions in lineage"],
        heatRationale:
          "3 questions in lineage, 0 branches, no linked concepts, fresh (last 3 days); Cool (32% heat)",
      }),
      x: heatEntry("x", {
        temperature: "warm",
        heatScore: 0.56,
        depth: "deep",
        questionsAsked: 3,
        quizCompleted: true,
        quizAccuracy: 0.8,
        depthSignals: ["3 questions in lineage", "quiz completed (80% accuracy)"],
        heatRationale:
          "3 questions in lineage, 0 branches, 1 linked concept, quizzed at 80% confidence, fresh (last 3 days); Warm (56% heat)",
      }),
      y: heatEntry("y", {
        temperature: "cold",
        heatScore: 0.09,
        depth: "surface",
        questionsAsked: 1,
        heatRationale:
          "1 question in lineage, 0 branches, no linked concepts, fresh (last 3 days); Cold (9% heat)",
      }),
    },
    legend: {
      scale: [
        { temperature: "cold", label: "Cold", minScore: 0, maxScore: 0.25, description: "Unexplored" },
        { temperature: "cool", label: "Cool", minScore: 0.25, maxScore: 0.5, description: "Familiar" },
        { temperature: "warm", label: "Warm", minScore: 0.5, maxScore: 0.7, description: "Practiced" },
        { temperature: "hot", label: "Hot", minScore: 0.7, maxScore: null, description: "Mastered" },
      ],
      depthLevels: [
        { depth: "surface", label: "Surface", description: "1–2 questions" },
        { depth: "moderate", label: "Moderate", description: "3–5 questions or 1–2 branches" },
        { depth: "deep", label: "Deep", description: "5+ questions, 3+ branches, or quiz completed" },
        { depth: "mastered", label: "Mastered", description: "Deep + spaced repetition passed" },
      ],
      thresholds: {
        coldMax: 0.25,
        coolMax: 0.5,
        warmMax: 0.7,
        surfaceMaxQuestions: 2,
        moderateMinQuestions: 3,
        deepMinQuestions: 5,
        moderateMinBranches: 1,
        deepMinBranches: 3,
      },
    },
  };
}

function treeFixture(): ConversationTree {
  return {
    id: "w",
    rootNodeId: "r",
    activeNodeId: "b",
    createdAt: "",
    updatedAt: "",
    nodes: {
      r: { id: "r", parentId: null, childrenIds: ["a"], role: "user", content: "Question", createdAt: "" },
      a: { id: "a", parentId: "r", childrenIds: ["b", "x", "y"], role: "assistant", content: "Answer", createdAt: "" },
      b: { id: "b", parentId: "a", childrenIds: [], role: "user", content: "Follow-up", createdAt: "" },
      x: { id: "x", parentId: "a", childrenIds: [], role: "user", content: "Branch X", highlightedContext: "Branch X", createdAt: "" },
      y: { id: "y", parentId: "a", childrenIds: [], role: "user", content: "Branch Y", highlightedContext: "Branch Y", createdAt: "" },
    },
  };
}

function gapsFixture(): GapAnalysisResponse {
  return {
    workspaceId: "ws-1",
    analyzedAt: "2026-12-15T00:00:00Z",
    totalGaps: 2,
    highSeverityCount: 1,
    mediumSeverityCount: 1,
    exploredDomains: ["Python Concurrency", "Database Engineering"],
    gaps: [
      {
        id: "db:acid_transactions",
        conceptName: "ACID Transactions & Isolation Levels",
        domain: "Database Engineering",
        severity: "medium",
        status: "weak_retention",
        dependentConcepts: ["Connection Pooling & Pool Sizing"],
        rationale: "Prerequisite for preventing data corruption.",
        suggestedAction: "Take a practice quiz on ACID Transactions & Isolation Levels to boost confidence score.",
        foundationalImportance: "foundational",
        explorationDepth: "surface",
        priorityScore: 0.82,
        priorityRank: 1,
        priorityFactors: [
          "weak retention",
          "surface exploration depth",
          "blocks 1 downstream concept",
          "20% confidence",
          "foundational prerequisite",
        ],
      },
      {
        id: "python:event_loop",
        conceptName: "Event Loops & Task Schedulers",
        domain: "Python Concurrency",
        severity: "high",
        status: "missing",
        dependentConcepts: ["Asyncio High-Level APIs"],
        rationale: "You explored Asyncio but have not mastered the prerequisite.",
        suggestedAction: "Explore fundamentals of Event Loops & Task Schedulers to ground downstream concepts.",
        foundationalImportance: "foundational",
        explorationDepth: "surface",
        priorityScore: 0.76,
        priorityRank: 2,
        priorityFactors: ["missing from workspace", "surface exploration depth", "foundational prerequisite"],
      },
    ],
  };
}

function mockApis() {
  vi.mocked(workspaceApi.getWorkspaceMastery).mockResolvedValue({
    workspaceId: "ws-1",
    totalConcepts: 0,
    overallScore: 0,
    distribution: { unexplored: 0, explored: 0, quizzed: 0, mastered: 0, stale: 0 },
    topMastered: [],
    needingReview: [],
    concepts: [],
  });
  vi.mocked(workspaceApi.getWorkspaceMasteryHeatmap).mockResolvedValue(heatmapFixture());
  vi.mocked(workspaceApi.getWorkspaceTimeline).mockResolvedValue(null);
  vi.mocked(workspaceApi.getWorkspaceKnowledgeGaps).mockResolvedValue(gapsFixture());
  vi.mocked(workspaceApi.getNextTopicRecommendations).mockResolvedValue({
    workspaceId: "ws-1",
    recommendations: [],
    activeFrontierDomains: [],
    generatedAt: "2026-12-15T00:00:00Z",
  });
  vi.mocked(workspaceApi.adoptKnowledgeGap).mockResolvedValue(null);
}

describe("Mastery heatmap overlay and exploration depth", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApis();
  });

  it("exposes a visible heatmap toggle that styles nodes with persisted heat and depth", async () => {
    render(<GraphCanvas tree={treeFixture()} workspaceId="ws-1" onSelectNode={vi.fn()} />);

    const toggle = screen.getByRole("button", { name: "Mastery heatmap" });
    expect(toggle).toBeVisible();
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(workspaceApi.getWorkspaceMasteryHeatmap).not.toHaveBeenCalled();
    expect(screen.queryByRole("group", { name: "Mastery heatmap legend" })).not.toBeInTheDocument();

    fireEvent.click(toggle);

    expect(toggle).toHaveAttribute("aria-pressed", "true");
    await waitFor(() =>
      expect(workspaceApi.getWorkspaceMasteryHeatmap).toHaveBeenCalledWith("ws-1")
    );

    const legend = await screen.findByRole("group", { name: "Mastery heatmap legend" });
    expect(legend).toHaveTextContent("Cold");
    expect(legend).toHaveTextContent("Unexplored");
    expect(legend).toHaveTextContent("Cool");
    expect(legend).toHaveTextContent("Familiar");
    expect(legend).toHaveTextContent("Warm");
    expect(legend).toHaveTextContent("Practiced");
    expect(legend).toHaveTextContent("Hot");
    expect(legend).toHaveTextContent("Mastered");
    expect(legend.textContent).toContain("○");
    expect(legend.textContent).toContain("●");

    await waitFor(() =>
      expect(within(screen.getByTestId("segment:r")).getByTestId("depth-indicator")).toHaveAttribute(
        "data-depth",
        "mastered"
      )
    );

    const entries: Array<[string, string, string, string]> = [
      ["segment:r", "hot", "mastered", "Mastered"],
      ["segment:b", "cool", "moderate", "Moderate"],
      ["segment:x", "warm", "deep", "Deep"],
      ["segment:y", "cold", "surface", "Surface"],
    ];
    for (const [segment, temperature, depth, label] of entries) {
      const wrapper = screen.getByTestId(segment);
      const indicator = within(wrapper).getByTestId("depth-indicator");
      expect(indicator).toHaveAttribute("data-temperature", temperature);
      expect(indicator).toHaveAttribute("data-depth", depth);
      expect(indicator).toHaveTextContent(label);
      const card = wrapper.querySelector("button[data-heat-temperature]");
      expect(card).toHaveAttribute("data-heat-temperature", temperature);
      expect(card).toHaveAttribute("data-exploration-depth", depth);
    }

    const masteredCard = screen
      .getByTestId("segment:r")
      .querySelector("button[data-heat-temperature]");
    expect(masteredCard).toHaveAccessibleDescription(/Exploration depth: Mastered/);
    expect(masteredCard).toHaveAttribute(
      "title",
      expect.stringContaining("Exploration depth: Mastered")
    );
    expect(masteredCard).toHaveAttribute(
      "title",
      expect.stringContaining("Hot (82% heat)")
    );
    expect(
      within(screen.getByTestId("segment:r"))
        .getByTestId("depth-indicator")
        .textContent
    ).toContain("spaced repetition passed");
  });

  it("refreshes the heatmap on concept-mastery-updated events and toggles off cleanly", async () => {
    render(<GraphCanvas tree={treeFixture()} workspaceId="ws-1" onSelectNode={vi.fn()} />);
    const toggle = screen.getByRole("button", { name: "Mastery heatmap" });
    fireEvent.click(toggle);
    await waitFor(() => expect(workspaceApi.getWorkspaceMasteryHeatmap).toHaveBeenCalledTimes(1));
    await screen.findByRole("group", { name: "Mastery heatmap legend" });

    fireEvent(window, new CustomEvent("concept-mastery-updated", { detail: { workspaceId: "ws-1" } }));
    await waitFor(() => expect(workspaceApi.getWorkspaceMasteryHeatmap).toHaveBeenCalledTimes(2));

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("group", { name: "Mastery heatmap legend" })).not.toBeInTheDocument();
    expect(within(screen.getByTestId("segment:r")).queryByTestId("depth-indicator")).not.toBeInTheDocument();
  });

  it("reports heatmap load failures honestly", async () => {
    vi.mocked(workspaceApi.getWorkspaceMasteryHeatmap).mockResolvedValue(null);
    render(<GraphCanvas tree={treeFixture()} workspaceId="ws-1" onSelectNode={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Mastery heatmap" }));

    expect(await screen.findByText(/Could not load mastery heatmap/)).toBeVisible();
  });

  it("renders prioritized shallow/weak gaps with rank, depth badge, and Start exploring action", async () => {
    const onStartTopic = vi.fn().mockResolvedValue(true);
    render(<KnowledgeSignalsPanel workspaceId="ws-1" onStartTopic={onStartTopic} />);

    expect(
      await screen.findByText("Prioritized focus areas — shallow and weak prerequisites first.")
    ).toBeVisible();
    const gapsSection = screen.getByRole("region", { name: "Knowledge gaps" });
    const items = within(gapsSection).getAllByRole("listitem");
    expect(items.length).toBeGreaterThanOrEqual(2);
    expect(items[0]).toHaveTextContent("ACID Transactions & Isolation Levels");
    expect(items[0]).toHaveTextContent("#1");
    expect(items[0]).toHaveTextContent("Surface depth");
    expect(items[0]).toHaveTextContent("weak retention");
    expect(items[0]).toHaveTextContent("surface exploration depth");
    expect(items[1]).toHaveTextContent("Event Loops & Task Schedulers");
    expect(items[1]).toHaveTextContent("#2");
    expect(within(items[0]).getByRole("button", { name: "Adopt gap" })).toBeVisible();

    fireEvent.click(within(items[0]).getByRole("button", { name: "Start exploring" }));

    await waitFor(() =>
      expect(onStartTopic).toHaveBeenCalledWith(
        expect.stringContaining("Teach me about ACID Transactions & Isolation Levels")
      )
    );
    expect(vi.mocked(onStartTopic).mock.calls[0][0]).toContain("Database Engineering");
    expect(vi.mocked(onStartTopic).mock.calls[0][0]).toContain("practice quiz");
  });

  it("reports start-exploring failures and unavailable chat honestly", async () => {
    const onStartTopic = vi.fn().mockRejectedValue(new Error("Chat is unavailable"));
    const { rerender } = render(
      <KnowledgeSignalsPanel workspaceId="ws-1" onStartTopic={onStartTopic} />
    );
    const firstStart = await screen.findAllByRole("button", { name: "Start exploring" });
    fireEvent.click(firstStart[0]);
    expect(await screen.findByText("Chat is unavailable")).toBeVisible();

    rerender(<KnowledgeSignalsPanel workspaceId="ws-1" />);
    const allStart = await screen.findAllByRole("button", { name: "Start exploring" });
    fireEvent.click(allStart[0]);
    expect(
      await screen.findByText(/workspace chat is unavailable here/i)
    ).toBeVisible();
  });

  it("wires Start exploring through GraphCanvas hosts", async () => {
    const onStartTopic = vi.fn().mockResolvedValue(undefined);
    render(
      <GraphCanvas
        tree={treeFixture()}
        workspaceId="ws-1"
        onSelectNode={vi.fn()}
        onStartTopic={onStartTopic}
      />
    );

    fireEvent.pointerDown(screen.getByRole("button", { name: "Canvas options" }), {
      button: 0,
      ctrlKey: false,
      pointerType: "mouse",
    });
    fireEvent.click(screen.getByRole("menuitem", { name: "Knowledge signals" }));
    const starts = await screen.findAllByRole("button", { name: "Start exploring" });
    fireEvent.click(starts[0]);

    await waitFor(() => expect(onStartTopic).toHaveBeenCalledTimes(1));
    expect(vi.mocked(onStartTopic).mock.calls[0][0]).toContain("ACID Transactions");
  });

  it("uses shared primitives and semantic heat tokens (no raw buttons or hardcoded colors)", () => {
    for (const file of [
      "GraphCanvas.tsx",
      "CanvasCard.tsx",
      "ThreadGraphNode.tsx",
      "KnowledgeSignalsPanel.tsx",
    ]) {
      const source = readFileSync(
        path.resolve(process.cwd(), "src/components/canvas", file),
        "utf8"
      );
      expect(source).not.toMatch(/<button\b/);
      expect(source).not.toMatch(/\b(?:bg|text|border|ring)-zinc-\d+/);
      expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    }
    const helper = readFileSync(
      path.resolve(process.cwd(), "src/components/canvas/masteryHeatmap.ts"),
      "utf8"
    );
    expect(helper).toMatch(/bg-heat-cold-bg|text-heat-cold/);
  });
});
