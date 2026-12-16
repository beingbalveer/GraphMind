import { describe, expect, it, vi } from "vitest";
import {
  GraphMindApiError,
  createNode,
  generateRoadmapFromPage,
  listWorkspaces,
  resolveActiveWorkspace,
  workspaceWebUrl,
  type ApiResponseLike,
  type FetchLike,
} from "../src/api";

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

describe("browser extension API client", () => {
  it("creates a node in the configured workspace with capture metadata", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch: FetchLike = async (url, init) => {
      calls.push({ url, init });
      return response(201, {
        id: "node-1",
        workspaceId: "ws_1",
        role: "user",
        content: "Hello world",
      });
    };

    const node = await createNode(
      { apiBaseUrl: "http://localhost:3300/", workspaceId: "ws_1", token: " secret-token " },
      {
        selection: "  Hello \n  world  ",
        url: "https://example.com/article#section",
        title: "  Example   Article ",
        capturedAt: "2026-12-15T10:00:00.000Z",
      },
      fakeFetch,
    );

    expect(node.id).toBe("node-1");
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe("http://localhost:3300/api/v1/workspaces/ws_1/nodes");
    expect(calls[0].init?.method).toBe("POST");
    expect(calls[0].init?.credentials).toBe("include");
    expect(headersOf(calls[0].init).Authorization).toBe("Bearer secret-token");
    expect(headersOf(calls[0].init)["Content-Type"]).toBe("application/json");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      role: "user",
      content: "Hello world",
      highlightedContext: "Hello world",
      metadata: {
        source: "browser-extension",
        sourceUrl: "https://example.com/article",
        pageTitle: "Example Article",
        capturedAt: "2026-12-15T10:00:00.000Z",
      },
    });
  });

  it("resolves the first workspace when the active workspace is unset", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch: FetchLike = async (url, init) => {
      calls.push({ url, init });
      if (url.includes("/api/v1/workspaces?")) {
        return response(200, {
          workspaces: [
            { id: "ws_first", name: "First workspace" },
            { id: "ws_second", name: "Second workspace" },
          ],
          total: 2,
        });
      }
      if (url.endsWith("/api/v1/workspaces/ws_first/nodes")) {
        return response(201, {
          id: "node-2",
          workspaceId: "ws_first",
          role: "user",
          content: "Selected text",
        });
      }
      throw new Error(`Unexpected request ${url}`);
    };

    const node = await createNode(
      { apiBaseUrl: "https://graphmind.example.com", token: "" },
      { selection: "Selected text", url: "https://example.com", title: "Example" },
      fakeFetch,
    );

    expect(calls.map((call) => call.url)).toEqual([
      "https://graphmind.example.com/api/v1/workspaces?limit=100&offset=0",
      "https://graphmind.example.com/api/v1/workspaces/ws_first/nodes",
    ]);
    expect(node.workspaceId).toBe("ws_first");
    expect(headersOf(calls[0].init).Authorization).toBeUndefined();
  });

  it("submits a roadmap job with idempotency key and page context", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fakeFetch: FetchLike = async (url, init) => {
      calls.push({ url, init });
      return response(202, { id: "job-1", status: "queued" });
    };

    const job = await generateRoadmapFromPage(
      { apiBaseUrl: "http://localhost:3300", token: "tok" },
      {
        selection: "Event loop phases",
        url: "https://example.com/js#intro",
        title: "JavaScript Event Loop",
        capturedAt: "2026-12-15T10:00:00.000Z",
      },
      { fetchImpl: fakeFetch, idempotencyKey: "idem-key-1" },
    );

    expect(job).toEqual({ id: "job-1", status: "queued" });
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe("http://localhost:3300/api/v1/roadmap/jobs");
    expect(calls[0].init?.method).toBe("POST");
    expect(headersOf(calls[0].init)["Idempotency-Key"]).toBe("idem-key-1");
    const body = JSON.parse(String(calls[0].init?.body));
    expect(body.title).toBe("JavaScript Event Loop");
    expect(body.referenceUrl).toBe("https://example.com/js");
    expect(body.prompt).toContain("https://example.com/js");
    expect(body.prompt).toContain("Event loop phases");
    expect(body.prompt.length).toBeGreaterThanOrEqual(10);
  });

  it("omits referenceUrl for localhost, private hosts, and non-standard ports", async () => {
    const blockedUrls = [
      "http://localhost:3300/docs",
      "https://app.localhost/notes",
      "http://127.0.0.1:8000/guide",
      "http://10.0.0.5/internal",
      "http://192.168.1.20/wiki",
      "http://172.16.4.2/runbook",
      "http://[::1]:8080/docs",
      "http://[fe80::1]/docs",
      "http://intranet/runbook",
      "http://printer.local/status",
      "https://example.com:8443/article",
      "https://docs.example.com:3000/page",
    ];
    const bodies: Array<Record<string, unknown>> = [];
    const fakeFetch: FetchLike = async (_url, init) => {
      bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
      return response(202, { id: `job-${bodies.length}`, status: "queued" });
    };
    const settings = { apiBaseUrl: "http://localhost:3300" };

    for (const url of blockedUrls) {
      await generateRoadmapFromPage(settings, { url, title: "Page" }, { fetchImpl: fakeFetch });
    }

    expect(bodies).toHaveLength(blockedUrls.length);
    bodies.forEach((body, index) => {
      expect(body.referenceUrl).toBeUndefined();
      expect(String(body.prompt)).toContain(blockedUrls[index]);
    });
  });

  it("keeps referenceUrl for public pages on standard ports", async () => {
    const bodies: Array<Record<string, unknown>> = [];
    const fakeFetch: FetchLike = async (_url, init) => {
      bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
      return response(202, { id: "job-ok", status: "queued" });
    };
    const settings = { apiBaseUrl: "http://localhost:3300" };
    const publicUrls = [
      "https://example.com/article#part",
      "http://example.com:80/article",
      "https://example.com:443/article",
      "https://[2606:4700:4700::1111]/article",
    ];

    for (const url of publicUrls) {
      await generateRoadmapFromPage(settings, { url, title: "Public" }, { fetchImpl: fakeFetch });
    }

    expect(bodies).toHaveLength(publicUrls.length);
    expect(bodies[0].referenceUrl).toBe("https://example.com/article");
    expect(bodies[1].referenceUrl).toBe("http://example.com/article");
    expect(bodies[2].referenceUrl).toBe("https://example.com/article");
    expect(bodies[3].referenceUrl).toBe("https://[2606:4700:4700::1111]/article");
  });

  it("generates a unique idempotency key when none is supplied", async () => {
    const keys: string[] = [];
    const fakeFetch: FetchLike = async (_url, init) => {
      keys.push(headersOf(init)["Idempotency-Key"]);
      return response(202, { id: "job-2" });
    };
    const settings = { apiBaseUrl: "http://localhost:3300" };
    await generateRoadmapFromPage(settings, { url: "https://example.com", title: "Example" }, { fetchImpl: fakeFetch });
    await generateRoadmapFromPage(settings, { url: "https://example.com", title: "Example" }, { fetchImpl: fakeFetch });

    expect(keys).toHaveLength(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBeTruthy();
    expect(keys[0]).not.toBe(keys[1]);
  });

  it("maps API errors to actionable GraphMind errors", async () => {
    const unauthorized: FetchLike = async () => response(401, { detail: "Session expired" });
    await expect(
      listWorkspaces({ apiBaseUrl: "http://localhost:3300" }, unauthorized),
    ).rejects.toMatchObject({
      name: "GraphMindApiError",
      code: "UNAUTHORIZED",
      status: 401,
      message: "Session expired",
    });

    const forbidden: FetchLike = async () => response(403, { detail: "Workspace read only" });
    await expect(
      createNode(
        { apiBaseUrl: "http://localhost:3300", workspaceId: "ws_1" },
        { selection: "Text", url: "https://example.com" },
        forbidden,
      ),
    ).rejects.toMatchObject({ code: "FORBIDDEN", status: 403 });

    const validation: FetchLike = async () =>
      response(422, { detail: [{ msg: "Content is required" }] });
    await expect(
      generateRoadmapFromPage(
        { apiBaseUrl: "http://localhost:3300" },
        { url: "https://example.com", title: "Example" },
        { fetchImpl: validation },
      ),
    ).rejects.toMatchObject({
      code: "VALIDATION_ERROR",
      status: 422,
      message: "Content is required",
    });

    const notFound: FetchLike = async () => response(404, {});
    await expect(
      createNode(
        { apiBaseUrl: "http://localhost:3300", workspaceId: "missing" },
        { selection: "Text", url: "https://example.com" },
        notFound,
      ),
    ).rejects.toMatchObject({ code: "NOT_FOUND", status: 404 });

    const network: FetchLike = async () => {
      throw new TypeError("Failed to fetch");
    };
    await expect(
      listWorkspaces({ apiBaseUrl: "http://localhost:3300" }, network),
    ).rejects.toMatchObject({ code: "NETWORK_ERROR" });
  });

  it("validates configuration and capture input before making requests", async () => {
    const fetchSpy = vi.fn<FetchLike>();
    await expect(
      listWorkspaces({ apiBaseUrl: "ftp://localhost" }, fetchSpy),
    ).rejects.toBeInstanceOf(GraphMindApiError);
    expect(fetchSpy).not.toHaveBeenCalled();

    await expect(
      createNode(
        { apiBaseUrl: "http://localhost:3300", workspaceId: "ws_1" },
        { selection: "   ", url: "https://example.com" },
        fetchSpy,
      ),
    ).rejects.toMatchObject({ code: "INVALID_CAPTURE" });
    await expect(
      generateRoadmapFromPage(
        { apiBaseUrl: "http://localhost:3300" },
        { url: "javascript:alert(1)" },
        { fetchImpl: fetchSpy },
      ),
    ).rejects.toMatchObject({ code: "INVALID_CAPTURE" });
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("errors with NO_WORKSPACE when no workspace exists", async () => {
    const fakeFetch: FetchLike = async () => response(200, { workspaces: [], total: 0 });
    await expect(
      resolveActiveWorkspace({ apiBaseUrl: "http://localhost:3300" }, fakeFetch),
    ).rejects.toMatchObject({ code: "NO_WORKSPACE" });
  });

  it("builds workspace links from the configured base URL", () => {
    expect(
      workspaceWebUrl({ apiBaseUrl: "https://graphmind.example.com/" }, "ws 1"),
    ).toBe("https://graphmind.example.com/w/ws%201");
  });
});
