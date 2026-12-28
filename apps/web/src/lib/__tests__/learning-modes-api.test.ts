import { afterEach, describe, expect, it, vi } from "vitest";
import {
  clearAnalogyVote,
  generateComparison,
  generateNodeAnalogies,
  getNodeAnalogies,
  listComparisons,
  submitComparisonAttempt,
  voteAnalogy,
} from "../learningModesApi";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("learningModesApi", () => {
  it("calls analogy endpoints with encoded paths and bodies", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ nodeId: "node 1", analogies: [] }))
      .mockResolvedValueOnce(jsonResponse({ nodeId: "node 1", analogies: [] }))
      .mockResolvedValueOnce(jsonResponse({ nodeId: "node 1", analogies: [] }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await getNodeAnalogies("ws 1", "node 1");
    await generateNodeAnalogies("ws 1", "node 1", { provider: "mock", model: "m" });
    await voteAnalogy("ws 1", "node 1", "anl_1", "resonated");
    await clearAnalogyVote("ws 1", "node 1", "anl_1");

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/workspaces/ws%201/nodes/node%201/analogies"
    );
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: "POST" });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
      provider: "mock",
      model: "m",
    });
    expect(fetchMock.mock.calls[2][1]).toMatchObject({ method: "PUT" });
    expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toEqual({
      vote: "resonated",
    });
    expect(fetchMock.mock.calls[2][0]).toContain("/analogies/anl_1/vote");
    expect(fetchMock.mock.calls[3][1]).toMatchObject({ method: "DELETE" });
  });

  it("calls comparison and attempt endpoints", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(jsonResponse({ id: "cmp_1" }))
      .mockResolvedValueOnce(jsonResponse({ id: "cma_1" }));
    vi.stubGlobal("fetch", fetchMock);

    await listComparisons("ws-1", "node-a");
    await generateComparison("ws-1", {
      nodeAId: "node-a",
      nodeBId: "node-b",
      provider: "mock",
    });
    await submitComparisonAttempt("ws-1", "cmp_1", {
      attemptId: "attempt-0001",
      answers: { ex_1: "WAL" },
    });

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/workspaces/ws-1/comparisons?nodeId=node-a"
    );
    expect(fetchMock.mock.calls[1][0]).toBe("/api/v1/workspaces/ws-1/comparisons");
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: "POST" });
    expect(fetchMock.mock.calls[2][0]).toBe(
      "/api/v1/workspaces/ws-1/comparisons/cmp_1/attempts"
    );
    expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toEqual({
      attemptId: "attempt-0001",
      answers: { ex_1: "WAL" },
    });
  });
});
