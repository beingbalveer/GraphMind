import { describe, expect, it } from "vitest";
import { hasGraphMindSession } from "../src/session";
import {
  DEFAULT_BASE_URL,
  SettingsValidationError,
  hostPermissionPattern,
  normalizeBaseUrl,
  settingsFromStorageValue,
  settingsToStorageValue,
} from "../src/settings";

describe("browser extension settings", () => {
  it("normalizes valid http(s) base URLs and rejects unsafe values", () => {
    expect(normalizeBaseUrl(" http://localhost:3300/ ")).toBe("http://localhost:3300");
    expect(normalizeBaseUrl("https://graphmind.example.com/app/")).toBe(
      "https://graphmind.example.com/app",
    );
    for (const invalid of [
      "",
      "ftp://localhost:3300",
      "javascript:alert(1)",
      "https://user:pass@example.com",
      "https://example.com?x=1",
      "https://example.com#hash",
      "not a url",
    ]) {
      expect(() => normalizeBaseUrl(invalid)).toThrow(SettingsValidationError);
    }
  });

  it("parses stored settings defensively with defaults", () => {
    expect(settingsFromStorageValue(null)).toEqual({
      apiBaseUrl: DEFAULT_BASE_URL,
      workspaceId: "",
      token: "",
    });
    expect(
      settingsFromStorageValue({
        apiBaseUrl: "http://127.0.0.1:3300/",
        workspaceId: " ws_1 ",
        token: " token ",
      }),
    ).toEqual({
      apiBaseUrl: "http://127.0.0.1:3300",
      workspaceId: "ws_1",
      token: "token",
    });
    expect(
      settingsFromStorageValue({ apiBaseUrl: "javascript:alert(1)", token: 42 }),
    ).toEqual({ apiBaseUrl: DEFAULT_BASE_URL, workspaceId: "", token: "" });
  });

  it("produces storage values, permission patterns, and session checks", async () => {
    expect(
      settingsToStorageValue({
        apiBaseUrl: "https://example.com/",
        workspaceId: " ws_2 ",
        token: " t ",
      }),
    ).toEqual({ apiBaseUrl: "https://example.com", workspaceId: "ws_2", token: "t" });

    expect(hostPermissionPattern("https://example.com/app/")).toBe("https://example.com/*");

    const seen: Array<{ url: string; name: string }> = [];
    const signedIn = await hasGraphMindSession("https://example.com/app", {
      get: async (details) => {
        seen.push(details);
        return { value: "cookie-token" };
      },
    });
    expect(signedIn).toBe(true);
    expect(seen[0]).toEqual({ url: "https://example.com/", name: "access_token" });

    const signedOut = await hasGraphMindSession("https://example.com", {
      get: async () => null,
    });
    expect(signedOut).toBe(false);
    const invalid = await hasGraphMindSession("not a url", {
      get: async () => ({ value: "x" }),
    });
    expect(invalid).toBe(false);
  });
});
