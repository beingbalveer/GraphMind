import { afterEach, describe, expect, it, vi } from "vitest";
import {
  handleContextMenuClick,
  requestTabPageCapture,
  resolveContextMenuCapture,
} from "../src/backgroundActions";
import type { PageCapture } from "../src/capture";

interface ChromeMock {
  storage: {
    local: {
      get: ReturnType<typeof vi.fn>;
      set: ReturnType<typeof vi.fn>;
      remove: ReturnType<typeof vi.fn>;
    };
  };
  tabs: { sendMessage: ReturnType<typeof vi.fn> };
}

function installChrome(overrides: Partial<ChromeMock> = {}): ChromeMock {
  const chromeMock: ChromeMock = {
    storage: {
      local: {
        get: vi.fn(async () => ({
          graphmindSettings: {
            apiBaseUrl: "http://localhost:3300",
            workspaceId: "ws_1",
            token: "tok",
          },
        })),
        set: vi.fn(async () => undefined),
        remove: vi.fn(async () => undefined),
      },
    },
    tabs: { sendMessage: vi.fn() },
    ...overrides,
  };
  (globalThis as unknown as { chrome: unknown }).chrome = chromeMock;
  return chromeMock;
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete (globalThis as unknown as { chrome?: unknown }).chrome;
});

describe("browser extension background capture", () => {
  it("requests page capture from the content script instead of relying on tab.url", async () => {
    const capture: PageCapture = {
      selection: "Selected passage",
      url: "https://docs.example.com/guide",
      title: "Guide",
      capturedAt: "2026-12-16T06:00:00.000Z",
    };
    const chromeMock = installChrome();
    chromeMock.tabs.sendMessage.mockResolvedValue({ ok: true, capture });

    const resolved = await requestTabPageCapture(9);

    expect(chromeMock.tabs.sendMessage).toHaveBeenCalledWith(9, {
      type: "GET_PAGE_CAPTURE",
    });
    expect(resolved).toEqual(capture);
  });

  it("ignores failed content-script responses and missing tab IDs", async () => {
    const chromeMock = installChrome();
    chromeMock.tabs.sendMessage.mockRejectedValue(new Error("Receiving end does not exist"));
    await expect(requestTabPageCapture(9)).resolves.toBeNull();
    await expect(requestTabPageCapture(undefined)).resolves.toBeNull();

    chromeMock.tabs.sendMessage.mockResolvedValue({ ok: false, error: "Unable to capture page" });
    await expect(requestTabPageCapture(9)).resolves.toBeNull();
  });

  it("resolves context-menu capture when Chrome redacts tab.url and tab.title", async () => {
    const chromeMock = installChrome();
    chromeMock.tabs.sendMessage.mockResolvedValue({
      ok: true,
      capture: {
        selection: "Page selection",
        url: "https://example.com/article",
        title: "Example Article",
        capturedAt: "2026-12-16T06:00:00.000Z",
      },
    });

    const capture = await resolveContextMenuCapture(
      { menuItemId: "graphmind-add-selection", selectionText: "  Menu selection  " },
      { id: 4 },
    );

    expect(chromeMock.tabs.sendMessage).toHaveBeenCalledWith(4, { type: "GET_PAGE_CAPTURE" });
    expect(capture).toEqual({
      url: "https://example.com/article",
      title: "Example Article",
      selection: "Menu selection",
    });
  });

  it("falls back to the context-menu selection text when the page capture has none", async () => {
    const capture = await resolveContextMenuCapture(
      { menuItemId: "graphmind-add-selection", selectionText: " Highlighted sentence " },
      { id: 2, url: "https://example.com/page", title: "Example" },
      async () => ({
        selection: "",
        url: "https://example.com/page",
        title: "Example",
        capturedAt: "2026-12-16T06:00:00.000Z",
      }),
    );

    expect(capture?.selection).toBe("Highlighted sentence");
    expect(capture?.url).toBe("https://example.com/page");
  });

  it("falls back to tab URL and title when the content script is unavailable", async () => {
    const capture = await resolveContextMenuCapture(
      { menuItemId: "graphmind-roadmap-page" },
      { id: 3, url: "https://example.com/public", title: "Public Page" },
      async () => null,
    );

    expect(capture).toMatchObject({
      url: "https://example.com/public",
      title: "Public Page",
      selection: "",
    });
  });

  it("reports no page URL only when neither content script nor tab has one", async () => {
    const capture = await resolveContextMenuCapture(
      { menuItemId: "graphmind-add-selection", selectionText: "Text" },
      { id: 5 },
      async () => null,
    );
    expect(capture).toBeNull();
  });

  it("creates a node from a context-menu selection with content-script capture", async () => {
    const chromeMock = installChrome();
    chromeMock.tabs.sendMessage.mockResolvedValue({
      ok: true,
      capture: {
        selection: "Selected quote",
        url: "https://docs.example.com/guide",
        title: "Guide",
        capturedAt: "2026-12-16T06:00:00.000Z",
      },
    });
    const fetchMock = vi.fn(async () =>
      jsonResponse(201, {
        id: "node-1",
        workspaceId: "ws_1",
        role: "user",
        content: "Selected quote",
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await handleContextMenuClick(
      { menuItemId: "graphmind-add-selection", selectionText: "Selected quote" },
      { id: 11 },
    );

    expect(result.ok).toBe(true);
    expect(chromeMock.tabs.sendMessage).toHaveBeenCalledWith(11, { type: "GET_PAGE_CAPTURE" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://localhost:3300/api/v1/workspaces/ws_1/nodes");
    expect(JSON.parse(String(init.body))).toMatchObject({
      content: "Selected quote",
      metadata: {
        source: "browser-extension",
        sourceUrl: "https://docs.example.com/guide",
        pageTitle: "Guide",
      },
    });
  });

  it("omits referenceUrl when generating a roadmap from a localhost page", async () => {
    const chromeMock = installChrome();
    chromeMock.tabs.sendMessage.mockResolvedValue({
      ok: true,
      capture: {
        selection: "Local notes",
        url: "http://localhost:3300/docs",
        title: "Local Docs",
        capturedAt: "2026-12-16T06:00:00.000Z",
      },
    });
    const fetchMock = vi.fn(async () => jsonResponse(202, { id: "job-1", status: "queued" }));
    vi.stubGlobal("fetch", fetchMock);

    const result = await handleContextMenuClick(
      { menuItemId: "graphmind-roadmap-page" },
      { id: 12 },
    );

    expect(result).toEqual({ ok: true, job: { id: "job-1", status: "queued" } });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://localhost:3300/api/v1/roadmap/jobs");
    const body = JSON.parse(String(init.body));
    expect(body.referenceUrl).toBeUndefined();
    expect(body.prompt).toContain("http://localhost:3300/docs");
  });

  it("uses injected dependencies and flashes a failure badge on errors", async () => {
    const setBadge = vi.fn();
    const addCapture = vi.fn(async () => ({ ok: false, error: "Request failed" }));
    const result = await handleContextMenuClick(
      { menuItemId: "graphmind-add-selection", selectionText: "Text" },
      { id: 21, url: "https://example.com" },
      {
        requestCapture: async () => null,
        loadSettings: async () => ({
          apiBaseUrl: "http://localhost:3300",
          workspaceId: "ws_1",
          token: "",
        }),
        addCapture,
        setBadge,
      },
    );

    expect(addCapture).toHaveBeenCalledWith(
      { apiBaseUrl: "http://localhost:3300", workspaceId: "ws_1", token: "" },
      { url: "https://example.com", title: "", selection: "Text" },
    );
    expect(result).toEqual({ ok: false, error: "Request failed" });
    expect(setBadge).toHaveBeenCalledWith(21, false);
  });
});
