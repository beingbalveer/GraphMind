import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../apiClient";
import {
  acceptRelatedConcept,
  crossWorkspaceMatchUrl,
  enrichNode,
  getCrossWorkspaceMatches,
  getRelatedConcepts,
  type CrossWorkspaceMatch,
} from "../discoveryApi";

vi.mock("../apiClient", () => ({ apiFetch: vi.fn() }));

describe("discoveryApi (BD-112)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("requests and posts workspace-scoped discovery payloads", async () => {
    vi.mocked(apiFetch).mockResolvedValue({});

    await getRelatedConcepts("ws-1", "node a", 4);
    expect(apiFetch).toHaveBeenCalledWith(
      "/workspaces/ws-1/discovery/related?node_id=node+a&limit=4",
      { signal: undefined }
    );

    await acceptRelatedConcept("ws-1", "node-a", "catalog:ai:rag_pipelines");
    expect(apiFetch).toHaveBeenCalledWith(
      "/workspaces/ws-1/discovery/related/accept",
      {
        method: "POST",
        body: JSON.stringify({
          nodeId: "node-a",
          suggestionId: "catalog:ai:rag_pipelines",
        }),
      }
    );

    await getCrossWorkspaceMatches("ws-1", "node-a");
    expect(apiFetch).toHaveBeenCalledWith(
      "/workspaces/ws-1/discovery/cross-workspace?node_id=node-a",
      { signal: undefined }
    );

    await enrichNode("ws-1", "node-a");
    expect(apiFetch).toHaveBeenCalledWith("/workspaces/ws-1/discovery/enrich", {
      method: "POST",
      body: JSON.stringify({ nodeId: "node-a" }),
    });
  });

  it("builds canonical cross-workspace links through @/lib/urls", () => {
    const withNode: CrossWorkspaceMatch = {
      workspaceId: "ws-2",
      workspaceName: "Python Lab",
      conceptName: "Async/Await",
      matchType: "concept",
      nodeId: "n-2",
      chatId: "chat-2",
    };
    const workspaceOnly: CrossWorkspaceMatch = {
      workspaceId: "ws-3",
      workspaceName: "Notes",
      conceptName: "Async/Await",
      matchType: "concept",
      nodeId: null,
      chatId: null,
    };
    expect(crossWorkspaceMatchUrl(withNode)).toBe(
      "/w/ws-2/chat/chat-2/canvas?node=n-2"
    );
    expect(crossWorkspaceMatchUrl(workspaceOnly)).toBe("/w/ws-3");
  });
});
