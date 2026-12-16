import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import type { ConversationTree } from "@graphmind/shared";

import { GhostSuggestions } from "../GhostSuggestions";
import { CrossWorkspaceNotice } from "../CrossWorkspaceNotice";
import { EnrichNodeAction } from "../EnrichNodeAction";
import { GraphCanvas } from "../GraphCanvas";
import { ConversationCanvasCard } from "../ThreadGraphNode";
import {
  acceptRelatedConcept,
  enrichNode,
  getCrossWorkspaceMatches,
  getRelatedConcepts,
  type RelatedConceptSuggestion,
} from "@/lib/discoveryApi";

vi.mock("@/lib/discoveryApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/discoveryApi")>();
  return {
    ...actual,
    getRelatedConcepts: vi.fn(),
    acceptRelatedConcept: vi.fn(),
    getCrossWorkspaceMatches: vi.fn(),
    enrichNode: vi.fn(),
  };
});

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
    useReactFlow: () => ({
      fitView: vi.fn(),
      zoomIn: vi.fn(),
      zoomOut: vi.fn(),
      setCenter: vi.fn(),
      setViewport: vi.fn(),
      getZoom: () => 0.9,
      getNodes: () => [],
      zoomTo: vi.fn(),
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
          return <Component key={node.id} data={node.data} />;
        })}
        {children}
      </div>
    ),
  };
});

function suggestionsFixture(): RelatedConceptSuggestion[] {
  return [
    {
      id: "catalog:frontend:virtual_dom_lifecycle",
      conceptId: "frontend:virtual_dom_lifecycle",
      name: "Component Lifecycle & Virtual DOM",
      description: "Declarative virtual node tree diffing and browser DOM patching.",
      domain: "Modern Frontend Architecture",
      source: "catalog",
      similarityScore: 0.82,
      suggestedPrompt: "Help me explore Component Lifecycle & Virtual DOM.",
    },
    {
      id: "catalog:frontend:streaming_ssr",
      conceptId: "frontend:streaming_ssr",
      name: "Streaming SSR & React Suspense",
      description: "Progressive HTML stream delivery and selective hydration.",
      domain: "Modern Frontend Architecture",
      source: "catalog",
      similarityScore: 0.74,
      suggestedPrompt: "Help me explore Streaming SSR & React Suspense.",
    },
    {
      id: "workspace:concept_123",
      conceptId: "concept_123",
      name: "Memoization Patterns",
      description: "Reuse expensive calculations across renders.",
      domain: "Modern Frontend Architecture",
      source: "workspace",
      similarityScore: 0.61,
      suggestedPrompt: "Help me explore Memoization Patterns.",
    },
  ];
}

function treeFixture(): ConversationTree {
  return {
    id: "w",
    rootNodeId: "r",
    activeNodeId: "a1",
    createdAt: "",
    updatedAt: "",
    nodes: {
      r: {
        id: "r",
        parentId: null,
        childrenIds: ["a1"],
        role: "user",
        content: "Explain React hooks",
        createdAt: "",
      },
      a1: {
        id: "a1",
        parentId: "r",
        childrenIds: [],
        role: "assistant",
        content: "React hooks manage state and effects in function components.",
        highlightedContext: "React Hooks",
        createdAt: "",
      },
    },
  };
}

describe("BD-112 smart discovery UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders related ghost suggestions with loading and accepts one into a real node", async () => {
    let resolveRelated: (value: {
      workspaceId: string;
      nodeId: string;
      available: boolean;
      suggestions: RelatedConceptSuggestion[];
    }) => void = () => {};
    vi.mocked(getRelatedConcepts).mockReturnValue(
      new Promise((resolve) => {
        resolveRelated = resolve;
      })
    );
    vi.mocked(acceptRelatedConcept).mockResolvedValue({
      node: { id: "new-node" } as never,
      suggestionId: "catalog:frontend:virtual_dom_lifecycle",
      conceptName: "Component Lifecycle & Virtual DOM",
    });
    const onAccepted = vi.fn();

    render(
      <GhostSuggestions workspaceId="ws-1" nodeId="a1" onAccepted={onAccepted} />
    );
    expect(
      screen.getByRole("status", { name: "Loading related concepts" })
    ).toBeVisible();

    resolveRelated({
      workspaceId: "ws-1",
      nodeId: "a1",
      available: true,
      suggestions: suggestionsFixture(),
    });

    expect(await screen.findByText("Component Lifecycle & Virtual DOM")).toBeVisible();
    expect(screen.getAllByRole("button", { name: /^Explore / })).toHaveLength(3);

    fireEvent.click(
      screen.getByRole("button", {
        name: "Explore Component Lifecycle & Virtual DOM",
      })
    );
    await waitFor(() =>
      expect(acceptRelatedConcept).toHaveBeenCalledWith(
        "ws-1",
        "a1",
        "catalog:frontend:virtual_dom_lifecycle"
      )
    );
    await waitFor(() => expect(onAccepted).toHaveBeenCalledWith("new-node"));
    await waitFor(() =>
      expect(
        screen.queryByText("Component Lifecycle & Virtual DOM")
      ).not.toBeInTheDocument()
    );
  });

  it("shows honest error, unavailable, and retry states for related suggestions", async () => {
    vi.mocked(getRelatedConcepts)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({
        workspaceId: "ws-1",
        nodeId: "a1",
        available: true,
        suggestions: suggestionsFixture(),
      });

    render(
      <GhostSuggestions workspaceId="ws-1" nodeId="a1" onAccepted={vi.fn()} />
    );
    expect(
      await screen.findByText(/Could not load related concepts/i)
    ).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: /Retry/ }));
    expect(await screen.findByText("Streaming SSR & React Suspense")).toBeVisible();

    vi.mocked(getRelatedConcepts).mockResolvedValue({
      workspaceId: "ws-1",
      nodeId: "a1",
      available: false,
      reason: "embedding_unavailable",
      suggestions: [],
    });
    const { unmount } = render(
      <GhostSuggestions workspaceId="ws-1" nodeId="a2" onAccepted={vi.fn()} />
    );
    expect(
      await screen.findByText(/Semantic suggestions need an embedding provider/i)
    ).toBeVisible();
    unmount();
  });

  it("hides the cross-workspace notice when no other owned workspace matches", async () => {
    vi.mocked(getCrossWorkspaceMatches).mockResolvedValue({
      workspaceId: "ws-1",
      matches: [],
    });
    const { container } = render(
      <CrossWorkspaceNotice workspaceId="ws-1" nodeId="a1" />
    );
    expect(
      screen.getByRole("status", { name: "Checking other workspaces" })
    ).toBeVisible();
    await waitFor(() =>
      expect(screen.queryByTestId("cross-workspace-notice")).not.toBeInTheDocument()
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("links a cross-workspace match through canonical URL helpers", async () => {
    vi.mocked(getCrossWorkspaceMatches).mockResolvedValue({
      workspaceId: "ws-1",
      matches: [
        {
          workspaceId: "ws-2",
          workspaceName: "Python Lab",
          conceptName: "React Hooks",
          matchType: "concept",
          nodeId: "n2",
          chatId: "c2",
        },
      ],
    });
    render(<CrossWorkspaceNotice workspaceId="ws-1" nodeId="a1" />);

    expect(await screen.findByTestId("cross-workspace-notice")).toBeVisible();
    expect(screen.getByText("React Hooks")).toBeVisible();
    expect(screen.getByText("Python Lab")).toBeVisible();
    const link = screen.getByRole("link", {
      name: "View notes for React Hooks in Python Lab",
    });
    expect(link).toHaveAttribute("href", "/w/ws-2/chat/c2/canvas?node=n2");
  });

  it("enriches a node with explicit loading, success, and honest error states", async () => {
    let resolveEnrich: (value: {
      workspaceId: string;
      sourceNodeId: string;
      node: { id: string };
      sources: [];
      provider: string;
    }) => void = () => {};
    vi.mocked(enrichNode).mockReturnValue(
      new Promise((resolve) => {
        resolveEnrich = resolve as typeof resolveEnrich;
      }) as never
    );
    const onEnriched = vi.fn();
    const { unmount } = render(
      <EnrichNodeAction workspaceId="ws-1" nodeId="a1" onEnriched={onEnriched} />
    );
    const button = screen.getByRole("button", { name: "Enrich this node" });
    expect(button).toBeVisible();
    fireEvent.click(button);

    expect(
      await screen.findByText(/Searching for recent articles and documentation/i)
    ).toBeVisible();
    resolveEnrich({
      workspaceId: "ws-1",
      sourceNodeId: "a1",
      node: { id: "web-1" },
      sources: [],
      provider: "fake_search",
    });
    await waitFor(() => expect(onEnriched).toHaveBeenCalledWith("web-1"));
    expect(await screen.findByText(/Added a \[Web Source\] sub-branch/i)).toBeVisible();
    unmount();

    vi.mocked(enrichNode).mockRejectedValue(
      new Error("Configure a Google search API key to research this roadmap.")
    );
    const onErrorEnriched = vi.fn();
    render(
      <EnrichNodeAction
        workspaceId="ws-1"
        nodeId="a1"
        onEnriched={onErrorEnriched}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Enrich this node" }));
    expect(await screen.findByText("Web enrichment unavailable")).toBeVisible();
    expect(
      screen.getByText("Configure a Google search API key to research this roadmap.")
    ).toBeVisible();
    expect(
      screen.getByText(/No source node was created; nothing was fabricated/i)
    ).toBeVisible();
    expect(onErrorEnriched).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Retry/ })).toBeVisible();
  });

  it("offers per-node enrichment through the existing node action menu", () => {
    const onEnrich = vi.fn();
    render(
      <ConversationCanvasCard
        item={{
          id: "segment:a1",
          kind: "conversation",
          title: "Answer",
          itemIds: ["a1"],
          selectionId: "a1",
          lane: "spine",
          parentId: null,
          originId: null,
          order: 0,
        }}
        selected={false}
        streaming={false}
        onSelect={vi.fn()}
        onEnrich={onEnrich}
      />
    );
    fireEvent.pointerDown(
      screen.getByRole("button", { name: "Actions for Answer" }),
      { button: 0, ctrlKey: false, pointerType: "mouse" }
    );
    fireEvent.click(screen.getByRole("menuitem", { name: "Enrich this node" }));
    expect(onEnrich).toHaveBeenCalledWith("a1");
  });

  it("waits for streaming to finish before fetching ghost suggestions", async () => {
    vi.mocked(getCrossWorkspaceMatches).mockResolvedValue({
      workspaceId: "ws-1",
      matches: [],
    });
    vi.mocked(getRelatedConcepts).mockResolvedValue({
      workspaceId: "ws-1",
      nodeId: "a1",
      available: true,
      suggestions: suggestionsFixture(),
    });
    const { rerender } = render(
      <GraphCanvas
        tree={treeFixture()}
        workspaceId="ws-1"
        chatId="c1"
        isStreaming
        onSelectNode={vi.fn()}
      />
    );

    expect(screen.queryByTestId("ghost-suggestions")).not.toBeInTheDocument();
    expect(getRelatedConcepts).not.toHaveBeenCalled();

    rerender(
      <GraphCanvas
        tree={treeFixture()}
        workspaceId="ws-1"
        chatId="c1"
        isStreaming={false}
        onSelectNode={vi.fn()}
      />
    );
    expect(await screen.findByTestId("ghost-suggestions")).toBeVisible();
    expect(getRelatedConcepts).toHaveBeenCalledWith("ws-1", "a1");
  });

  it("wires ghost suggestions, cross-workspace notice, and enrichment into the canvas", async () => {
    vi.mocked(getRelatedConcepts).mockResolvedValue({
      workspaceId: "ws-1",
      nodeId: "a1",
      available: true,
      suggestions: suggestionsFixture(),
    });
    vi.mocked(getCrossWorkspaceMatches).mockResolvedValue({
      workspaceId: "ws-1",
      matches: [
        {
          workspaceId: "ws-2",
          workspaceName: "Python Lab",
          conceptName: "React Hooks",
          matchType: "title",
          nodeId: "n2",
          chatId: "c2",
        },
      ],
    });
    vi.mocked(acceptRelatedConcept).mockResolvedValue({
      node: { id: "new-node" } as never,
      suggestionId: "catalog:frontend:virtual_dom_lifecycle",
      conceptName: "Component Lifecycle & Virtual DOM",
    });
    const onDiscoveryNodeCreated = vi.fn();
    render(
      <GraphCanvas
        tree={treeFixture()}
        workspaceId="ws-1"
        chatId="c1"
        onSelectNode={vi.fn()}
        onDiscoveryNodeCreated={onDiscoveryNodeCreated}
      />
    );

    expect(await screen.findByTestId("ghost-suggestions")).toBeVisible();
    expect(await screen.findByTestId("cross-workspace-notice")).toBeVisible();
    expect(
      await screen.findByRole("button", { name: "Enrich this node" })
    ).toBeVisible();

    fireEvent.click(
      screen.getByRole("button", {
        name: "Explore Component Lifecycle & Virtual DOM",
      })
    );
    await waitFor(() =>
      expect(onDiscoveryNodeCreated).toHaveBeenCalledWith("new-node")
    );
  });
});
