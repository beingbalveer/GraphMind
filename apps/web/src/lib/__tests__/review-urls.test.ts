import { describe, expect, it } from "vitest";
import { buildCanvasUrl, buildReviewUrl, buildWorkspaceUrl } from "../urls";

describe("review URL helpers", () => {
  it("builds the canonical workspace review path without query identity", () => {
    const url = buildReviewUrl("ws-123");
    expect(url).toBe("/w/ws-123/review");
    expect(url).not.toContain("?");
    expect(url).not.toContain("workspaceId=");
    expect(buildReviewUrl("ws-123")).not.toBe(buildWorkspaceUrl("ws-123"));
  });

  it("keeps decay deep links on the canonical canvas route with a node param", () => {
    expect(buildCanvasUrl("ws-123", "chat-9", { node: "node-7" })).toBe(
      "/w/ws-123/chat/chat-9/canvas?node=node-7"
    );
  });
});
