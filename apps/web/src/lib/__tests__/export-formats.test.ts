import { afterEach, describe, expect, it, vi } from "vitest";
import { buildObsidianOutline, downloadExportBlob } from "../exportUtils";
import {
  fetchWorkspaceExport,
  importWorkspaceFile,
  importWorkspaceUrl,
  type WorkspaceExportArchive,
} from "../workspaceApi";
import { ApiError } from "../apiClient";

const archive: WorkspaceExportArchive = {
  exportVersion: "1",
  exportedAt: "2026-12-15T00:00:00Z",
  workspace: { id: "ws-1", name: "Systems Design", description: "Distributed systems notes" },
  counts: { nodes: 2, edges: 1, concepts: 1, flashcards: 1, files: 0 },
  nodes: [
    {
      id: "node-aaaaaaaa1111",
      parentId: null,
      role: "user",
      content: "Explain event loops",
      provider: "openai",
      model: "gpt-4o-mini",
    },
    {
      id: "node-bbbbbbbb2222",
      parentId: "node-aaaaaaaa1111",
      role: "assistant",
      content: "An event loop schedules callbacks.",
      provider: "openai",
      model: "gpt-4o-mini",
    },
  ],
  edges: [
    {
      id: "e1",
      sourceId: "node-aaaaaaaa1111",
      targetId: "node-bbbbbbbb2222",
      relationType: "branch",
    },
  ],
  concepts: [
    {
      id: "c1",
      name: "Event Loops",
      description: "Scheduling mechanism",
      masteryLevel: "explored",
      confidenceScore: 0.5,
    },
  ],
  flashcards: [
    {
      id: "f1",
      sourceNodeId: "node-bbbbbbbb2222",
      question: "What is an event loop?",
      answer: "A scheduler",
      position: 0,
    },
  ],
  files: [],
};

describe("BD-120 workspace export utilities", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("builds an Obsidian-compatible Markdown outline with wikilinks and hierarchy", () => {
    const output = buildObsidianOutline(archive);

    expect(output).toMatch(/^---\n/);
    expect(output).toContain('title: "Systems Design"');
    expect(output).toContain("# Systems Design");
    expect(output).toContain("[[Event Loops]]");
    expect(output).toContain("[[Node-node-aaa]]");
    expect(output).toContain("## Graph outline");
    expect(output).toContain("Explain event loops");
    expect(output).toContain("- Parent: [[Node-node-aaa]]");
    expect(output).toContain("[[Node-node-aaa]] --> [[Node-node-bbb]]");
    expect(output).toContain("**Question:** What is an event loop?");
    expect(output).toContain("**Answer:** A scheduler");
  });

  it("downloads a binary Blob with the server filename", () => {
    const createObjectURL = vi.fn(() => "blob:mock");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: createObjectURL });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: revokeObjectURL });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    let downloadName = "";
    const createElement = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const element = createElement(tag);
      if (tag === "a") {
        Object.defineProperty(element, "download", {
          configurable: true,
          get: () => downloadName,
          set: (value: string) => {
            downloadName = value;
          },
        });
      }
      return element;
    });

    downloadExportBlob(new Blob(["deck"], { type: "application/octet-stream" }), "deck.apkg");

    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(downloadName).toBe("deck.apkg");
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:mock");
  });

  it("fetches a workspace export blob and parses Content-Disposition filename", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(new Blob(["graph TD\n"], { type: "text/plain" }), {
        status: 200,
        headers: {
          "content-type": "text/plain; charset=utf-8",
          "content-disposition": 'attachment; filename="systems_graph.mmd"',
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await fetchWorkspaceExport("ws-1", "mermaid");

    expect(fetchMock).toHaveBeenCalledWith("/api/v1/workspaces/ws-1/export/mermaid", {
      method: "GET",
      credentials: "include",
    });
    expect(result.filename).toBe("systems_graph.mmd");
    expect(result.mediaType).toContain("text/plain");
    expect(Object.prototype.toString.call(result.blob)).toBe("[object Blob]");
    expect(result.blob.size).toBeGreaterThan(0);
  });

  it("refreshes the session and replays an export download after a 401", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Could not validate credentials" }), {
          status: 401,
          headers: { "content-type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 200 }))
      .mockResolvedValueOnce(
        new Response(new Blob(["graph TD\n  A --> B\n"], { type: "text/plain" }), {
          status: 200,
          headers: {
            "content-type": "text/plain; charset=utf-8",
            "content-disposition": 'attachment; filename="systems_graph.mmd"',
          },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);

    const result = await fetchWorkspaceExport("ws-1", "mermaid");

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/workspaces/ws-1/export/mermaid");
    expect(fetchMock.mock.calls[0][1]).toEqual({ method: "GET", credentials: "include" });
    expect(fetchMock.mock.calls[1]).toEqual([
      "/api/v1/auth/refresh",
      { method: "POST", credentials: "include" },
    ]);
    expect(fetchMock.mock.calls[2][0]).toBe("/api/v1/workspaces/ws-1/export/mermaid");
    expect(fetchMock.mock.calls[2][1]).toEqual({ method: "GET", credentials: "include" });
    expect(result.filename).toBe("systems_graph.mmd");
    expect(result.mediaType).toContain("text/plain");
    expect(Object.prototype.toString.call(result.blob)).toBe("[object Blob]");
    expect(result.blob.size).toBeGreaterThan(0);
  });

  it("throws a structured ApiError when an export request fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ error: { code: "HTTP_404", message: "Workspace not found" } }),
          { status: 404, headers: { "content-type": "application/json" } },
        ),
      ),
    );

    await expect(fetchWorkspaceExport("ws-1", "pdf")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "Workspace not found",
    });
  });

  it("posts URL imports and returns the persisted draft summary", async () => {
    const payload = {
      workspaceId: "ws-1",
      rootNodeId: "node-1",
      kind: "youtube",
      title: "Async Python",
      provenance: {
        kind: "youtube",
        title: "Async Python",
        fetched_at: "2026-12-15T00:00:00Z",
        chunk_count: 1,
        extraction_method: "youtube_captions",
      },
      createdNodes: 3,
      createdEdges: 2,
      createdConcepts: 2,
      chunkCount: 1,
      warnings: [],
      extractionMethod: "youtube_captions",
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(payload), {
        status: 201,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await importWorkspaceUrl(
      "ws-1",
      "https://www.youtube.com/watch?v=abc123",
    );

    expect(result.rootNodeId).toBe("node-1");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/workspaces/ws-1/import");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      sourceUrl: "https://www.youtube.com/watch?v=abc123",
    });
  });

  it("uploads document imports as multipart FormData", async () => {
    const payload = {
      workspaceId: "ws-1",
      rootNodeId: "node-2",
      kind: "document",
      title: "notes",
      provenance: {
        kind: "document",
        title: "notes",
        filename: "notes.md",
        fetched_at: "2026-12-15T00:00:00Z",
        chunk_count: 1,
        extraction_method: "document_text",
      },
      createdNodes: 2,
      createdEdges: 1,
      createdConcepts: 1,
      chunkCount: 1,
      warnings: [],
      extractionMethod: "document_text",
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(payload), {
        status: 201,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["# Notes\n\nBody"], "notes.md", { type: "text/markdown" });

    const result = await importWorkspaceFile("ws-1", file);

    expect(result.kind).toBe("document");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/workspaces/ws-1/import");
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
    expect(init.headers["Content-Type"]).toBeUndefined();
  });

  it("surfaces structured import errors from the API envelope", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: {
              code: "TRANSCRIPT_UNAVAILABLE",
              message: "This YouTube video has no public captions available to import",
              recoverable: true,
              nextAction: "retry",
            },
          }),
          { status: 502, headers: { "content-type": "application/json" } },
        ),
      ),
    );

    const error = await importWorkspaceUrl("ws-1", "https://youtube.com/watch?v=x").catch(
      (err) => err,
    );
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(502);
    expect((error as ApiError).code).toBe("TRANSCRIPT_UNAVAILABLE");
    expect((error as ApiError).recoverable).toBe(true);
  });
});
