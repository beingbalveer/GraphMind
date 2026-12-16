import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import type { ConversationTree, WeeklyKnowledgeReport } from "@graphmind/shared";
import { GraphCanvas } from "../GraphCanvas";
import { Button } from "@/components/ui/button";
import { ConversationCanvasCard } from "../ThreadGraphNode";
import * as teachBackApi from "@/lib/teachBackApi";
import * as weeklyReportApi from "@/lib/weeklyReportApi";

vi.mock("@/lib/teachBackApi", () => ({
  listTeachBackSessions: vi.fn(async () => []),
  getTeachBackSession: vi.fn(),
  startTeachBackSession: vi.fn(),
  evaluateTeachBackSession: vi.fn(),
  completeTeachBackSession: vi.fn(),
}));

vi.mock("@/lib/weeklyReportApi", () => ({
  getWeeklyReport: vi.fn(async () => null),
  dismissWeeklyReport: vi.fn(),
  applyWeeklyReportItemAction: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

const camera = vi.hoisted(() => ({fitView:vi.fn(),zoomIn:vi.fn(),zoomOut:vi.fn(),setViewport:vi.fn(),
  setCenter:vi.fn(),getZoom:() => 0.9,getNodes:() => [],zoomTo:vi.fn()}));

vi.mock("@/lib/canvasApi", () => ({
  readCanvasLayout: vi.fn(async () => ({ layout: null, revision: 0 })),
  writeCanvasLayout: vi.fn(async (_w, _c, _k, revision, layout) => ({ layout, revision: revision + 1 })),
}));

vi.mock("@/lib/workspaceApi", () => ({
  getWorkspaceMastery: vi.fn(async () => null),
  getWorkspaceTimeline: vi.fn(async () => ({workspaceId:"w",totalEvents:2,milestones:[],events:[
    {id:"1",timestamp:"2026-10-01T00:00:00Z",eventType:"node_created",title:"Start",entityId:"r",isMilestone:false},
    {id:"2",timestamp:"2026-10-05T00:00:00Z",eventType:"branch_created",title:"Branch",entityId:"x",isMilestone:true},
  ]})),
}));

vi.mock("@xyflow/react", async () => {
  const real = await vi.importActual<typeof import("@xyflow/react")>("@xyflow/react");
  return { ...real,
    ReactFlowProvider: ({ children }: {children: React.ReactNode}) => children,
    useViewport: () => ({ x: 0, y: 0, zoom: 0.9 }),
    useNodesInitialized: () => true,
    useReactFlow: () => camera,
    Handle: () => null,
    Background: () => null,
    Controls: () => null,
    MiniMap: () => <div data-testid="minimap" />,
    ReactFlow: ({nodes, nodeTypes, edges, children, onNodeDragStop, panOnScroll, panOnScrollMode, zoomOnScroll, zoomOnPinch, zoomOnDoubleClick, translateExtent}: {nodes: Array<{id: string; data: unknown; position:{x:number;y:number};type:string}>;
      edges:Array<{id:string;sourceHandle?:string;targetHandle?:string}>;
      nodeTypes: Record<string, React.ComponentType<{data: unknown}>>; children: React.ReactNode;
      onNodeDragStop?: (event:null,node:unknown) => void; panOnScroll?: boolean; panOnScrollMode?: string;
      zoomOnScroll?: boolean; zoomOnPinch?: boolean; zoomOnDoubleClick?: boolean; translateExtent?: [[number, number], [number, number]]}) => (
      <div data-testid="react-flow" data-pan-on-scroll={panOnScroll} data-pan-on-scroll-mode={panOnScrollMode}
        data-zoom-on-scroll={zoomOnScroll} data-zoom-on-pinch={zoomOnPinch} data-zoom-on-double-click={zoomOnDoubleClick}
        data-translate-extent={JSON.stringify(translateExtent)}>
        {nodes.map(node => { const Component = nodeTypes[node.type]; return (
        <div key={node.id} data-testid={node.id} data-position={JSON.stringify(node.position)}><Component data={node.data} /></div>
      ); })}{edges.map(edge => <span key={edge.id} data-testid={`edge:${edge.id}`} data-source-handle={edge.sourceHandle ?? ""} data-target-handle={edge.targetHandle ?? ""} />)}
      <Button aria-label="Move first card" onClick={() => onNodeDragStop?.(null,{...nodes[0],position:{x:600,y:900}})}>Move</Button>
      <Button aria-label="Move branch card" onClick={() => onNodeDragStop?.(null,{...nodes.find(n=>n.id==='segment:x'),position:{x:600,y:900}})}>Move branch</Button>{children}</div>),
  };
});

const tree: ConversationTree = { id: "w", rootNodeId: "r", activeNodeId: "b", createdAt: "", updatedAt: "", nodes: {
  r: {id:"r",parentId:null,childrenIds:["a"],role:"user",content:"Question",createdAt:""},
  a: {id:"a",parentId:"r",childrenIds:["b","x"],role:"assistant",content:"Answer",createdAt:""},
  b: {id:"b",parentId:"a",childrenIds:[],role:"user",content:"Follow-up",createdAt:""},
  x: {id:"x",parentId:"a",childrenIds:[],role:"user",content:"Branch question",highlightedContext:"Detailed branch",createdAt:""},
} };

describe("shared conversation canvas", () => {
  it("keeps advanced controls hidden and selects the actual branch message", () => {
    const onSelect = vi.fn();
    render(<GraphCanvas tree={tree} onSelectNode={onSelect} />);
    expect(screen.queryByTestId("minimap")).not.toBeInTheDocument();
    expect(screen.queryByText(/Galaxy/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", {name:"Detailed branch"}));
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect).toHaveBeenCalledWith("x");
    expect(screen.getByRole("button", {name:"Canvas options"})).toBeVisible();
    expect(screen.getByTestId("edge:segment:r->segment:x")).toHaveAttribute("data-source-handle", "branch");
    expect(screen.getByTestId("edge:segment:r->segment:x")).toHaveAttribute("data-target-handle", "branch");
  });

  it("pans with vertical wheel scrolling and only zooms through the controls", () => {
    render(<GraphCanvas tree={tree} onSelectNode={vi.fn()} />);
    const flow = screen.getByTestId("react-flow");
    expect(flow).toHaveAttribute("data-pan-on-scroll", "true");
    expect(flow).toHaveAttribute("data-pan-on-scroll-mode", "vertical");
    expect(flow).toHaveAttribute("data-zoom-on-scroll", "false");
    expect(flow).toHaveAttribute("data-zoom-on-pinch", "false");
    expect(flow).toHaveAttribute("data-zoom-on-double-click", "false");
    const extent = JSON.parse(flow.getAttribute("data-translate-extent") ?? "null");
    expect(extent).toHaveLength(2);
    expect(extent.flat().every(Number.isFinite)).toBe(true);
    expect(screen.getByRole("button", {name:"Zoom in"})).toBeVisible();
  });

  it("does not move segments when selecting a branch or streaming content", () => {
    const props = {tree, onSelectNode:vi.fn()};
    const {rerender} = render(<GraphCanvas {...props} />);
    fireEvent.click(screen.getByRole("button", {name:"Move first card"}));
    const before = screen.getByTestId("segment:r").getAttribute("data-position");
    expect(before).toBe('{"x":600,"y":900}');
    const changed = {...tree,activeNodeId:"x",nodes:{...tree.nodes,x:{...tree.nodes.x,content:"More streamed text"}}};
    rerender(<GraphCanvas {...props} tree={changed} isStreaming isSidePeekOpen />);
    expect(screen.getByTestId("segment:r")).toHaveAttribute("data-position",before);
  });

  it("fits on first measurement and exposes working fit/zoom controls", async () => {
    camera.fitView.mockClear();
    camera.zoomIn.mockClear();
    const fitRef = {current:null as (() => void)|null};
    render(<GraphCanvas tree={tree} onSelectNode={vi.fn()} onFitViewRef={fitRef} />);
    await waitFor(() => expect(camera.fitView).toHaveBeenCalled());
    expect(fitRef.current).not.toBeNull();
    fireEvent.click(screen.getByRole("button", {name:"Zoom in"}));
    expect(camera.zoomIn).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("button", {name:"Fit canvas"}));
    expect(camera.fitView.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("restores manual branch positions after read-only timeline replay", async () => {
    const historyTree = {...tree,nodes:{...tree.nodes,
      r:{...tree.nodes.r,createdAt:"2026-10-01T00:00:00Z"},a:{...tree.nodes.a,createdAt:"2026-10-01T00:00:00Z"},
      b:{...tree.nodes.b,createdAt:"2026-10-02T00:00:00Z"},x:{...tree.nodes.x,createdAt:"2026-10-03T00:00:00Z"}}};
    camera.fitView.mockClear();
    render(<GraphCanvas tree={historyTree} workspaceId="w" onSelectNode={vi.fn()} />);
    await waitFor(() => expect(camera.fitView).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button",{name:"Move branch card"}));
    expect(screen.getByTestId("segment:x")).toHaveAttribute("data-position",'{"x":600,"y":900}');
    fireEvent.pointerDown(screen.getByRole("button",{name:"Canvas options"}), {button:0, ctrlKey:false, pointerType:"mouse"});
    fireEvent.click(screen.getByRole("menuitem",{name:"Open timeline"}));
    await waitFor(() => expect(screen.getByRole("button",{name:"Jump to Start"})).toBeVisible());
    fireEvent.click(screen.getByRole("button",{name:"Jump to Start"}));
    await waitFor(() => expect(screen.queryByTestId("segment:x")).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("button",{name:"Exit Timeline Replay"}));
    await waitFor(() => expect(screen.getByTestId("segment:x")).toHaveAttribute("data-position",'{"x":600,"y":900}'));
  });

  it("exits timeline replay with the Escape key and returns to the current graph", async () => {
    const historyTree = {...tree,nodes:{...tree.nodes,
      r:{...tree.nodes.r,createdAt:"2026-10-01T00:00:00Z"},a:{...tree.nodes.a,createdAt:"2026-10-01T00:00:00Z"},
      b:{...tree.nodes.b,createdAt:"2026-10-02T00:00:00Z"},x:{...tree.nodes.x,createdAt:"2026-10-03T00:00:00Z"}}};
    render(<GraphCanvas tree={historyTree} workspaceId="w" onSelectNode={vi.fn()} />);
    fireEvent.pointerDown(screen.getByRole("button",{name:"Canvas options"}), {button:0, ctrlKey:false, pointerType:"mouse"});
    fireEvent.click(screen.getByRole("menuitem",{name:"Open timeline"}));
    await waitFor(() => expect(screen.getByRole("button",{name:"Jump to Start"})).toBeVisible());
    fireEvent.click(screen.getByRole("button",{name:"Jump to Start"}));
    await waitFor(() => expect(screen.queryByTestId("segment:x")).not.toBeInTheDocument());
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("button",{name:"Exit Timeline Replay"})).not.toBeInTheDocument());
    expect(screen.getByTestId("segment:x")).toBeInTheDocument();
  });

  it("confirms deletion using the original thread root and supports cancel", async () => {
    const onDelete=vi.fn();
    const canvasClick = vi.fn();
    render(<div onClick={canvasClick}><ConversationCanvasCard item={{id:"segment:last",kind:"conversation",title:"A branch",itemIds:["last"],
      selectionId:"last",threadId:"original-root",lane:"side",parentId:"main",originId:"a",order:0}}
      selected={false} streaming={false} onSelect={vi.fn()} onDelete={onDelete} /></div>);
    fireEvent.pointerDown(screen.getByRole("button",{name:"Actions for A branch"}), {button:0, ctrlKey:false, pointerType:"mouse"});
    fireEvent.click(screen.getByRole("menuitem",{name:"Delete branch"}));
    expect(screen.getByRole("alertdialog",{name:"Delete branch?"})).toBeVisible();
    fireEvent.click(screen.getByRole("button",{name:"Cancel"}));
    expect(onDelete).not.toHaveBeenCalled();
    expect(canvasClick).not.toHaveBeenCalled();
    fireEvent.pointerDown(screen.getByRole("button",{name:"Actions for A branch"}), {button:0, ctrlKey:false, pointerType:"mouse"});
    fireEvent.click(screen.getByRole("menuitem",{name:"Delete branch"}));
    fireEvent.click(screen.getByRole("button",{name:"Delete branch"}));
    expect(onDelete).toHaveBeenCalledWith("original-root");
  });

  it("opens teach-back from a canvas node action with the node's workspace and assistant message", async () => {
    render(<GraphCanvas tree={tree} workspaceId="w" onSelectNode={vi.fn()} />);
    const actionButtons = screen.getAllByRole("button", { name: /^Actions for / });
    expect(actionButtons.length).toBeGreaterThan(0);
    fireEvent.pointerDown(actionButtons[0], { button: 0, ctrlKey: false, pointerType: "mouse" });
    fireEvent.click(screen.getByRole("menuitem", { name: "Teach it back" }));
    await waitFor(() =>
      expect(teachBackApi.listTeachBackSessions).toHaveBeenCalledWith("w", "a", expect.anything())
    );
    expect(await screen.findByRole("heading", { name: "Explain this topic in your own words" })).toBeVisible();
  });

  it("does not offer teach-back on canvas cards during timeline replay", async () => {
    vi.mocked(teachBackApi.listTeachBackSessions).mockClear();
    render(<GraphCanvas tree={tree} workspaceId="w" onSelectNode={vi.fn()} />);
    fireEvent.pointerDown(screen.getByRole("button", { name: "Canvas options" }), { button: 0, ctrlKey: false, pointerType: "mouse" });
    fireEvent.click(screen.getByRole("menuitem", { name: "Open timeline" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Jump to Start" })).toBeVisible());
    expect(screen.queryByRole("button", { name: /^Actions for / })).not.toBeInTheDocument();
  });

  it("mounts the weekly knowledge report card and reopens it from the canvas actions menu", async () => {
    const report: WeeklyKnowledgeReport = {
      id: "wkr_canvas",
      workspaceId: "w",
      weekStart: "2026-12-14T00:00:00Z",
      weekEnd: "2026-12-20T00:00:00Z",
      generatedAt: "2026-12-16T10:00:00Z",
      dismissedAt: null,
      dismissed: false,
      insight: null,
      items: [],
    };
    vi.mocked(weeklyReportApi.getWeeklyReport).mockResolvedValueOnce(report);
    vi.mocked(weeklyReportApi.dismissWeeklyReport).mockResolvedValueOnce({
      ...report,
      dismissed: true,
      dismissedAt: "2026-12-16T12:00:00Z",
    });
    render(<GraphCanvas tree={tree} workspaceId="w" onSelectNode={vi.fn()} />);
    expect(await screen.findByTestId("weekly-knowledge-report")).toBeVisible();

    fireEvent.pointerDown(screen.getByRole("button", { name: "Canvas options" }), { button: 0, ctrlKey: false, pointerType: "mouse" });
    fireEvent.click(screen.getByRole("menuitem", { name: "Weekly report" }));
    expect(screen.getByTestId("weekly-knowledge-report")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss weekly report" }));
    await waitFor(() => expect(screen.queryByTestId("weekly-knowledge-report")).not.toBeInTheDocument());

    vi.mocked(weeklyReportApi.getWeeklyReport).mockResolvedValueOnce({
      ...report,
      dismissed: true,
      dismissedAt: "2026-12-16T12:00:00Z",
    });
    fireEvent.pointerDown(screen.getByRole("button", { name: "Canvas options" }), { button: 0, ctrlKey: false, pointerType: "mouse" });
    fireEvent.click(screen.getByRole("menuitem", { name: "Weekly report" }));
    expect(await screen.findByTestId("weekly-knowledge-report")).toBeVisible();
    expect(await screen.findByText("Dismissed")).toBeVisible();
  });
});
