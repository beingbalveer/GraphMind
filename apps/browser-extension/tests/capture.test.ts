import { describe, expect, it } from "vitest";
import {
  CaptureValidationError,
  buildCapturePayload,
  buildPagePayload,
  buildRoadmapPrompt,
  buildRoadmapTitle,
  isPublicReferenceUrl,
  normalizePageUrl,
  normalizeSelection,
} from "../src/capture";

describe("browser extension capture logic", () => {
  it("normalizes whitespace and truncates long selections", () => {
    expect(normalizeSelection("  Hello \n\n  world\t!  ")).toBe("Hello world !");
    const long = "a".repeat(2500);
    const normalized = normalizeSelection(long, 2000);
    expect(normalized.length).toBeLessThanOrEqual(2000);
    expect(normalized.endsWith("…")).toBe(true);
  });

  it("validates page URLs and strips fragments", () => {
    expect(normalizePageUrl("https://example.com/path#section")).toBe(
      "https://example.com/path",
    );
    expect(() => normalizePageUrl("javascript:alert(1)")).toThrow(CaptureValidationError);
    expect(() => normalizePageUrl("not a url")).toThrow(CaptureValidationError);
  });

  it("builds a capture payload with title fallback", () => {
    const capture = buildCapturePayload({
      selection: " Important   quote ",
      url: "https://docs.example.com/guide#part",
      title: "  ",
      capturedAt: "2026-12-15T10:00:00.000Z",
    });
    expect(capture).toEqual({
      selection: "Important quote",
      url: "https://docs.example.com/guide",
      title: "docs.example.com",
      capturedAt: "2026-12-15T10:00:00.000Z",
    });
  });

  it("rejects empty selections for clip capture but allows page capture", () => {
    expect(() =>
      buildCapturePayload({ selection: "   ", url: "https://example.com" }),
    ).toThrow(CaptureValidationError);
    expect(
      buildPagePayload({ selection: "", url: "https://example.com", title: "Example" }).selection,
    ).toBe("");
  });

  it("classifies public versus local/private reference URLs", () => {
    expect(isPublicReferenceUrl("https://example.com/docs")).toBe(true);
    expect(isPublicReferenceUrl("http://example.com:80/docs")).toBe(true);
    expect(isPublicReferenceUrl("https://example.com:443/docs")).toBe(true);
    expect(isPublicReferenceUrl("http://localhost/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://localhost:3300/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://127.0.0.1/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://169.254.169.254/latest/meta-data")).toBe(false);
    expect(isPublicReferenceUrl("http://192.168.0.10/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://[::1]/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://[fc00::1]/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://[2001:db8::1]/docs")).toBe(false);
    expect(isPublicReferenceUrl("https://example.com:8443/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://intranet/docs")).toBe(false);
    expect(isPublicReferenceUrl("http://service.internal/docs")).toBe(false);
    expect(isPublicReferenceUrl("ftp://example.com/docs")).toBe(false);
    expect(isPublicReferenceUrl("https://user:pass@example.com/docs")).toBe(false);
    expect(isPublicReferenceUrl("not a url")).toBe(false);
  });

  it("bounds roadmap title and prompt sizes", () => {
    const capture = buildPagePayload({
      selection: "x".repeat(9000),
      url: "https://example.com/very/long/path",
      title: "T".repeat(250),
    });
    const title = buildRoadmapTitle(capture);
    expect(title.length).toBeLessThanOrEqual(180);
    expect(title.endsWith("…")).toBe(true);
    const prompt = buildRoadmapPrompt(capture);
    expect(prompt.length).toBeLessThanOrEqual(8000);
    expect(prompt).toContain("https://example.com/very/long/path");
    expect(prompt.length).toBeGreaterThanOrEqual(10);
  });
});
