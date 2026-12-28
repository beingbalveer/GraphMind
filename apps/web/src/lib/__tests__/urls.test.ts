import { describe, expect, it } from "vitest";
import {
  buildChatUrl,
  buildNodeUrl,
  buildPlannerUrl,
  buildSettingsUrl,
  buildWorkspaceUrl,
} from "../urls";

describe("workspace URL helpers", () => {
  it("builds the canonical study planner route from the workspace path", () => {
    expect(buildPlannerUrl("ws-123")).toBe("/w/ws-123/planner");
    expect(buildPlannerUrl("ws with space")).toBe("/w/ws with space/planner");
  });

  it("keeps planner navigation distinct from settings, workspace landing and node deep links", () => {
    expect(buildPlannerUrl("ws-1")).not.toBe(buildSettingsUrl("ws-1"));
    expect(buildPlannerUrl("ws-1")).not.toBe(buildWorkspaceUrl("ws-1"));
    expect(buildPlannerUrl("ws-1")).not.toBe(buildChatUrl("ws-1", "chat-1"));
    expect(buildNodeUrl("ws-1", "chat-1", "node-1")).toBe(
      "/w/ws-1/chat/chat-1?node=node-1",
    );
  });
});
