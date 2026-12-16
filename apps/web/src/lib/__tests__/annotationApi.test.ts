import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  createNodeAnnotation,
  deleteNodeAnnotation,
  listNodeAnnotations,
  listWorkspaceAnnotations,
  reexplainNode,
  updateNodeAnnotation,
} from "../annotationApi";
import { ApiError } from "../apiClient";

describe("annotationApi", () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it("lists workspace annotations from the encoded endpoint", async () => {
    const annotations = [
      {
        id: "ann_1",
        workspaceId: "ws_1",
        nodeId: "node_1",
        userId: "user_1",
        type: "note",
        content: "Remember this",
        createdAt: "2026-12-15T00:00:00Z",
        updatedAt: "2026-12-15T00:00:00Z",
      },
    ];
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => annotations,
    });

    const result = await listWorkspaceAnnotations("ws_1");
    expect(result).toEqual(annotations);
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/annotations",
      expect.objectContaining({ method: "GET", credentials: "include" })
    );
  });

  it("creates, lists, updates and deletes node annotations", async () => {
    const created = {
      id: "ann_1",
      workspaceId: "ws_1",
      nodeId: "node_1",
      userId: "user_1",
      type: "insight",
      content: "Like a journal",
      createdAt: "2026-12-15T00:00:00Z",
      updatedAt: "2026-12-15T00:00:00Z",
    };
    global.fetch = vi.fn().mockResolvedValueOnce({
      ok: true,
      status: 201,
      json: async () => created,
    });

    const createResult = await createNodeAnnotation("ws_1", "node_1", {
      type: "insight",
      content: "Like a journal",
    });
    expect(createResult).toEqual(created);
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/nodes/node_1/annotations",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ type: "insight", content: "Like a journal" }),
      })
    );

    global.fetch = vi.fn().mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => [created],
    });
    await expect(listNodeAnnotations("ws_1", "node_1")).resolves.toEqual([created]);

    const updated = { ...created, content: "Updated insight" };
    global.fetch = vi.fn().mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => updated,
    });
    await expect(
      updateNodeAnnotation("ws_1", "node_1", "ann_1", {
        content: "Updated insight",
      })
    ).resolves.toEqual(updated);
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/nodes/node_1/annotations/ann_1",
      expect.objectContaining({
        method: "PATCH",
        body: JSON.stringify({ content: "Updated insight" }),
      })
    );

    global.fetch = vi.fn().mockResolvedValueOnce({ ok: true, status: 204 });
    await expect(
      deleteNodeAnnotation("ws_1", "node_1", "ann_1")
    ).resolves.toBeNull();
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/nodes/node_1/annotations/ann_1",
      expect.objectContaining({ method: "DELETE" })
    );
  });

  it("requests re-explanation with the selected angle and provider config", async () => {
    const response = {
      node: {
        id: "node_reexplain",
        workspaceId: "ws_1",
        parentId: "node_user",
        role: "assistant",
        content: "Simpler explanation",
        positionX: 0,
        positionY: 0,
        metadata: { reexplain: true, reexplainAngle: "simpler" },
        createdAt: "2026-12-15T00:00:00Z",
        updatedAt: "2026-12-15T00:00:00Z",
      },
      angle: "simpler",
      sourceNodeId: "node_assistant",
      edgeId: "edge_1",
    };
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 201,
      json: async () => response,
    });

    const result = await reexplainNode("ws_1", "node_assistant", {
      angle: "simpler",
      provider: "mock",
      model: "mock-model",
      baseUrl: "http://localhost:11434/v1",
    });
    expect(result).toEqual(response);
    expect(global.fetch).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/nodes/node_assistant/reexplain",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          angle: "simpler",
          provider: "mock",
          model: "mock-model",
          baseUrl: "http://localhost:11434/v1",
        }),
      })
    );
  });

  it("surfaces structured MODEL_NOT_CONFIGURED errors from re-explain", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      json: async () => ({
        error: {
          code: "MODEL_NOT_CONFIGURED",
          message: "Configure a model provider before re-explaining this response.",
        },
      }),
    });

    await expect(
      reexplainNode("ws_1", "node_1", { angle: "technical", provider: "gemini" })
    ).rejects.toMatchObject({
      status: 503,
      code: "MODEL_NOT_CONFIGURED",
    });
    await expect(
      reexplainNode("ws_1", "node_1", { angle: "technical", provider: "gemini" })
    ).rejects.toBeInstanceOf(ApiError);
  });
});
