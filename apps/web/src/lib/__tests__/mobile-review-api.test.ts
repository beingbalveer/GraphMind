import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../apiClient";
import {
  countMobileReviewCards,
  gradeMobileReviewCard,
  loadMobileReviewQueue,
} from "../mobileReviewApi";

const NOW = new Date("2026-12-15T12:00:00.000Z");

function jsonResponse(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 404 ? "Not Found" : "OK",
    json: async () => body,
  };
}

type Handler = (url: string, init?: RequestInit) => ReturnType<typeof jsonResponse>;

function mockFetch(handler: Handler) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    handler(String(input), init),
  );
  global.fetch = fn as unknown as typeof fetch;
  return fn;
}

describe("mobileReviewApi", () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    global.fetch = originalFetch;
  });

  it("prefers the review queue and summary API when available", async () => {
    const fetchMock = mockFetch((url) => {
      if (url.startsWith("/api/v1/workspaces/ws_1/reviews/queue")) {
        return jsonResponse(200, {
          workspaceId: "ws_1",
          items: [
            {
              id: "future",
              workspaceId: "ws_1",
              sourceNodeId: "n1",
              question: "Future?",
              answer: "Later.",
              position: 2,
              isDue: false,
              overdueDays: 0,
              dueAt: "2026-12-20T10:00:00.000Z",
              schedule: { dueAt: "2026-12-20T10:00:00.000Z", state: "review" },
            },
            {
              id: "due",
              workspaceId: "ws_1",
              sourceNodeId: "n1",
              question: "Due?",
              answer: "Now.",
              position: 1,
              isDue: true,
              overdueDays: 2,
              dueAt: "2026-12-13T10:00:00.000Z",
              schedule: { dueAt: "2026-12-13T10:00:00.000Z", state: "review" },
            },
          ],
          total: 12,
          dueToday: 4,
          overdue: 2,
        });
      }
      if (url === "/api/v1/workspaces/ws_1/reviews/summary") {
        return jsonResponse(200, {
          workspaceId: "ws_1",
          dueToday: 5,
          overdue: 3,
          totalCards: 12,
        });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    const result = await loadMobileReviewQueue("ws_1", { now: NOW });

    expect(result.source).toBe("review-api");
    expect(result.gradingAvailable).toBe(true);
    expect(result.cards.map((card) => card.id)).toEqual(["due", "future"]);
    expect(result.counts).toEqual({ due: 5, overdue: 3, total: 12 });
    expect(result.cards[0].overdueDays).toBe(2);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/workspaces/ws_1/reviews/queue?limit=100&offset=0",
      expect.objectContaining({ method: "GET", credentials: "include" }),
    );
  });

  it("falls back to persisted graph flashcards when review endpoints are absent", async () => {
    const fetchMock = mockFetch((url) => {
      if (url.startsWith("/api/v1/workspaces/ws_1/reviews/queue")) {
        return jsonResponse(404, { detail: "Not Found" });
      }
      if (url === "/api/v1/workspaces/ws_1/graph") {
        return jsonResponse(200, {
          workspace: { id: "ws_1", name: "Workspace" },
          nodes: [
            { id: "n1", workspaceId: "ws_1" },
            { id: "n2", workspaceId: "ws_1" },
            { id: "n3", workspaceId: "ws_1" },
          ],
          edges: [],
        });
      }
      if (url === "/api/v1/workspaces/ws_1/nodes/n1/flashcards") {
        return jsonResponse(200, [
          {
            id: "unscheduled",
            workspaceId: "ws_1",
            sourceNodeId: "n1",
            question: "New card?",
            answer: "No schedule.",
            position: 1,
          },
          {
            id: "future",
            workspaceId: "ws_1",
            sourceNodeId: "n1",
            question: "Future card?",
            answer: "Later.",
            position: 0,
            dueAt: "2026-12-20T10:00:00.000Z",
          },
        ]);
      }
      if (url === "/api/v1/workspaces/ws_1/nodes/n2/flashcards") {
        return jsonResponse(500, { detail: "Boom" });
      }
      if (url === "/api/v1/workspaces/ws_1/nodes/n3/flashcards") {
        return jsonResponse(200, [
          {
            id: "overdue",
            workspaceId: "ws_1",
            sourceNodeId: "n3",
            question: "Overdue card?",
            answer: "Yesterday.",
            position: 0,
            nextReviewAt: "2026-12-14T09:00:00.000Z",
          },
        ]);
      }
      throw new Error(`Unexpected request ${url}`);
    });

    const result = await loadMobileReviewQueue("ws_1", { now: NOW });

    expect(result.source).toBe("flashcards");
    expect(result.gradingAvailable).toBe(false);
    expect(result.cards.map((card) => card.id)).toEqual(["overdue", "unscheduled"]);
    expect(result.counts).toEqual({ due: 2, overdue: 1, total: 3 });
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/reviews/summary"),
      ),
    ).toBe(false);
  });

  it("derives counts from queue data when the summary endpoint is unavailable", async () => {
    mockFetch((url) => {
      if (url.startsWith("/api/v1/workspaces/ws_1/reviews/queue")) {
        return jsonResponse(200, {
          items: [
            {
              id: "a",
              workspaceId: "ws_1",
              sourceNodeId: "n1",
              question: "Q",
              answer: "A",
              position: 0,
              dueAt: "2026-12-14T10:00:00.000Z",
            },
            {
              id: "b",
              workspaceId: "ws_1",
              sourceNodeId: "n1",
              question: "Q2",
              answer: "A2",
              position: 1,
              dueAt: "2026-12-20T10:00:00.000Z",
            },
          ],
        });
      }
      if (url === "/api/v1/workspaces/ws_1/reviews/summary") {
        return jsonResponse(404, { detail: "Not Found" });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    const result = await loadMobileReviewQueue("ws_1", { now: NOW });

    expect(result.source).toBe("review-api");
    expect(result.counts).toEqual({ due: 1, overdue: 1, total: 2 });
  });

  it("returns an empty fallback queue for a workspace without nodes", async () => {
    mockFetch((url) => {
      if (url.startsWith("/api/v1/workspaces/ws_1/reviews/queue")) {
        return jsonResponse(404, { detail: "Not Found" });
      }
      if (url === "/api/v1/workspaces/ws_1/graph") {
        return jsonResponse(200, {
          workspace: { id: "ws_1", name: "Empty" },
          nodes: [],
          edges: [],
        });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    const result = await loadMobileReviewQueue("ws_1", { now: NOW });
    expect(result.cards).toEqual([]);
    expect(result.counts).toEqual({ due: 0, overdue: 0, total: 0 });
    expect(result.gradingAvailable).toBe(false);
  });

  it("surfaces non-404 review API failures instead of masking them", async () => {
    mockFetch((url) => {
      if (url.startsWith("/api/v1/workspaces/ws_1/reviews/queue")) {
        return jsonResponse(500, { detail: "Review service down" });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    await expect(loadMobileReviewQueue("ws_1", { now: NOW })).rejects.toBeInstanceOf(
      ApiError,
    );
  });

  it("grades a card using the rating contract", async () => {
    const fetchMock = mockFetch((url, init) => {
      if (url === "/api/v1/workspaces/ws_1/reviews/cards/card%2F1/grade") {
        expect(init?.method).toBe("POST");
        expect(init?.body).toBe(JSON.stringify({ rating: "good" }));
        return jsonResponse(200, {
          flashcardId: "card/1",
          rating: "good",
          nextDueAt: "2026-12-18T10:00:00.000Z",
          intervalDays: 3,
        });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    const result = await gradeMobileReviewCard("ws_1", "card/1", "good");
    expect(result).toEqual({
      flashcardId: "card/1",
      rating: "good",
      nextDueAt: "2026-12-18T10:00:00.000Z",
      intervalDays: 3,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("counts unscheduled, due, and overdue cards consistently", () => {
    expect(
      countMobileReviewCards(
        [
          { dueAt: null, nextReviewAt: null },
          { dueAt: "2026-12-14T09:00:00.000Z" },
          { dueAt: "2026-12-15T18:00:00.000Z" },
        ],
        NOW,
      ),
    ).toEqual({ due: 2, overdue: 1, total: 3 });
  });
});
