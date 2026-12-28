// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const read = (relative: string) =>
  readFileSync(path.resolve(process.cwd(), relative), "utf8");

describe("PWA manifest and service worker contract", () => {
  it("exports a web app manifest with standalone display and icons", () => {
    const source = read("src/app/manifest.ts");
    expect(source).toContain("MetadataRoute.Manifest");
    expect(source).toContain('short_name: "GraphMind"');
    expect(source).toContain('display: "standalone"');
    expect(source).toContain('start_url: "/"');
    expect(source).toContain("icons:");
    expect(source).toContain("/icon.svg");
    expect(source).toContain("purpose: \"maskable\"");
  });

  it("wires manifest metadata and service worker registration into the root layout", () => {
    const layout = read("src/app/layout.tsx");
    expect(layout).toContain('manifest: "/manifest.webmanifest"');
    expect(layout).toContain("ServiceWorkerRegistrar");
    const registrar = read("src/components/pwa/ServiceWorkerRegistrar.tsx");
    expect(registrar).toContain('"serviceWorker" in navigator');
    expect(registrar).toContain('register("/sw.js"');
  });

  it("serves the service worker without stale caching headers", () => {
    const config = read("next.config.ts");
    expect(config).toContain('source: "/sw.js"');
    expect(config).toContain("no-cache");
    expect(config).toContain("Service-Worker-Allowed");
    expect(config).toContain("/manifest.webmanifest");
  });

  it("never caches authenticated API responses or mutations in the service worker", () => {
    const sw = read("public/sw.js");
    expect(sw).toContain('addEventListener("install"');
    expect(sw).toContain('addEventListener("activate"');
    expect(sw).toContain('addEventListener("fetch"');
    expect(sw).toContain('request.method !== "GET"');
    expect(sw).toContain('url.pathname.startsWith("/api/")');
    expect(sw).toContain("isApiRequest(url)");
    expect(sw).toContain("if (isApiRequest(url)) return;");
    expect(sw).not.toContain("/api/v1/auth");
    // App shell/static cache only; no token or credential handling.
    expect(sw).not.toMatch(/localStorage|Authorization|credentials:|auth\/login/);
  });
});
