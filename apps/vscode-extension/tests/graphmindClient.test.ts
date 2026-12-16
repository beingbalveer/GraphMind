import { describe, expect, it, vi } from "vitest";
import {
  GraphMindClientError,
  buildNodePayload,
  buildWebWorkspaceUrl,
  computeLineRange,
  explainSelection,
  normalizeHttpBaseUrl,
  resolveWorkspaceId,
  type ApiResponseLike,
  type ExplainSelectionInput,
  type FetchLike,
} from "../src/graphmindClient";

function response(status: number, body: unknown): ApiResponseLike {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 404 ? "Not Found" : "OK",
    json: async () => body,
  };
}

function headersOf(init?: RequestInit): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

const SELECTION: ExplainSelectionInput = {
  text: "  const x = compute();  ",
  filePath: "/repo/src/app.ts",
  relativePath: "src/app.ts",
  startLine: 12,
  endLine: 14,
  languageId: "typescript",
};

describe("VS Code GraphMind client", () => {
  it("creates a node with selection metadata in the configured workspace", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch: FetchLike = async (url, init) => {
      calls.push({ url, init });
      return response(201, {
        id: "node-1",
        workspaceId: "ws_1",
        role: "user",
        content: "const x = compute();",
      });
    };

    const result = await explainSelection(
      { apiBaseUrl: "http://localhost:8300/", token: " tok ", workspaceId: "ws_1" },
      SELECTION,
      fakeFetch,
    );

    expect(result.workspaceId).toBe("ws_1");
    expect(result.node.id).toBe("node-1");
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe("http://localhost:8300/api/v1/workspaces/ws_1/nodes");
    expect(calls[0].init?.method).toBe("POST");
    expect(headersOf(calls[0].init).Authorization).toBe("Bearer tok");
    expect(headersOf(calls[0].init)["Content-Type"]).toBe("application/json");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      role: "user",
      content: "const x = compute();",
      highlightedContext: "const x = compute();",
      metadata: {
        source: "vscode",
        filePath: "/repo/src/app.ts",
        relativePath: "src/app.ts",
        startLine: 12,
        endLine: 14,
        languageId: "typescript",
      },
    });
  });

  it("resolves the first available workspace when none is configured", async () => {
    const calls: string[] = [];
    const fakeFetch: FetchLike = async (url, init) => {
      calls.push(url);
      if (url.includes("/api/v1/workspaces?")) {
        return response(200, {
          workspaces: [{ id: "ws_active", name: "Active workspace" }],
          total: 1,
        });
      }
      if (url.endsWith("/api/v1/workspaces/ws_active/nodes")) {
        expect(headersOf(init).Authorization).toBe("Bearer tok");
        return response(201, {
          id: "node-2",
          workspaceId: "ws_active",
          role: "user",
          content: "hello",
        });
      }
      throw new Error(`Unexpected request ${url}`);
    };

    const result = await explainSelection(
      { apiBaseUrl: "https://api.graphmind.example.com", token: "tok" },
      { ...SELECTION, text: "hello" },
      fakeFetch,
    );

    expect(result.workspaceId).toBe("ws_active");
    expect(calls).toEqual([
      "https://api.graphmind.example.com/api/v1/workspaces?limit=100&offset=0",
      "https://api.graphmind.example.com/api/v1/workspaces/ws_active/nodes",
    ]);
  });

  it("computes 1-based line ranges and trims trailing empty lines", () => {
    expect(
      computeLineRange({ line: 0, character: 2 }, { line: 0, character: 8 }),
    ).toEqual({ startLine: 1, endLine: 1 });
    expect(
      computeLineRange({ line: 9, character: 4 }, { line: 11, character: 0 }),
    ).toEqual({ startLine: 10, endLine: 11 });
    expect(
      computeLineRange({ line: 9, character: 4 }, { line: 11, character: 3 }),
    ).toEqual({ startLine: 10, endLine: 12 });
  });

  it("rejects empty selections and invalid metadata before calling the API", async () => {
    const fetchSpy = vi.fn<FetchLike>();
    await expect(
      explainSelection(
        { apiBaseUrl: "http://localhost:8300", token: "tok", workspaceId: "ws" },
        { ...SELECTION, text: "  " },
        fetchSpy,
      ),
    ).rejects.toMatchObject({ code: "EMPTY_SELECTION" });
    expect(fetchSpy).not.toHaveBeenCalled();

    expect(() =>
      buildNodePayload({ ...SELECTION, startLine: 0 }),
    ).toThrow(GraphMindClientError);
    expect(() =>
      buildNodePayload({ ...SELECTION, endLine: 2 }),
    ).toThrow(GraphMindClientError);
  });

  it("reports actionable errors for auth, validation, network, and config failures", async () => {
    const unauthorized: FetchLike = async () => response(401, { detail: "Invalid token" });
    await expect(
      explainSelection(
        { apiBaseUrl: "http://localhost:8300", token: "bad", workspaceId: "ws" },
        SELECTION,
        unauthorized,
      ),
    ).rejects.toMatchObject({
      code: "UNAUTHORIZED",
      status: 401,
      message: "Invalid token",
    });

    const forbidden: FetchLike = async () => response(403, {});
    await expect(
      explainSelection(
        { apiBaseUrl: "http://localhost:8300", token: "tok", workspaceId: "ws" },
        SELECTION,
        forbidden,
      ),
    ).rejects.toMatchObject({ code: "FORBIDDEN", status: 403 });

    const validation: FetchLike = async () =>
      response(422, { detail: [{ msg: "Node content is required" }] });
    await expect(
      explainSelection(
        { apiBaseUrl: "http://localhost:8300", token: "tok", workspaceId: "ws" },
        SELECTION,
        validation,
      ),
    ).rejects.toMatchObject({
      code: "VALIDATION_ERROR",
      status: 422,
      message: "Node content is required",
    });

    const notFound: FetchLike = async () => response(404, { detail: "Workspace missing" });
    await expect(
      explainSelection(
        { apiBaseUrl: "http://localhost:8300", token: "tok", workspaceId: "missing" },
        SELECTION,
        notFound,
      ),
    ).rejects.toMatchObject({ code: "NOT_FOUND", status: 404 });

    const network: FetchLike = async () => {
      throw new TypeError("Failed to fetch");
    };
    await expect(
      explainSelection(
        { apiBaseUrl: "http://localhost:8300", token: "tok", workspaceId: "ws" },
        SELECTION,
        network,
      ),
    ).rejects.toMatchObject({ code: "NETWORK_ERROR" });

    await expect(
      explainSelection(
        { apiBaseUrl: "ftp://localhost:8300", token: "tok", workspaceId: "ws" },
        SELECTION,
        network,
      ),
    ).rejects.toMatchObject({ code: "INVALID_CONFIG" });
  });

  it("errors with NO_WORKSPACE when the account has no workspaces", async () => {
    const fakeFetch: FetchLike = async () => response(200, { workspaces: [], total: 0 });
    await expect(
      resolveWorkspaceId({ apiBaseUrl: "http://localhost:8300", token: "tok" }, fakeFetch),
    ).rejects.toMatchObject({ code: "NO_WORKSPACE" });
  });

  it("builds workspace links and validates web base URLs", () => {
    expect(buildWebWorkspaceUrl("http://localhost:3300/", "ws 1")).toBe(
      "http://localhost:3300/w/ws%201",
    );
    expect(() => normalizeHttpBaseUrl("not-a-url", "Web URL")).toThrow(
      GraphMindClientError,
    );
  });
});
