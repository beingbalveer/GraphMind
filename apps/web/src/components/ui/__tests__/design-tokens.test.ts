// @vitest-environment node
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(path.resolve(process.cwd(), "src/app/globals.css"), "utf8");

describe("GraphMind Calm token contract", () => {
  it.each([
    "--surface-raised:",
    "--foreground-subtle:",
    "--border-strong:",
    "--focus-ring:",
    "--overlay:",
    "--chat-content-max: 50rem",
  ])("defines %s in the theme", (token) => expect(css).toContain(token));

  it("defines every semantic role for dark mode", () => {
    const darkBlock = css.slice(css.indexOf(".dark"));
    for (const token of ["--surface-raised:", "--foreground-subtle:", "--border-strong:", "--focus-ring:", "--overlay:"]) {
      expect(darkBlock).toContain(token);
    }
  });

  const neutralizedMotion = [
    "scroll-behavior: auto !important",
    "animation-duration: 0.01ms !important",
    "animation-iteration-count: 1 !important",
    "transition-duration: 0.01ms !important",
  ];

  it("neutralizes motion for the OS prefers-reduced-motion preference", () => {
    const match = css.match(
      /@media \(prefers-reduced-motion: reduce\)\s*\{([\s\S]*?)\n\}/,
    );
    expect(match).not.toBeNull();
    for (const declaration of neutralizedMotion) {
      expect(match![1]).toContain(declaration);
    }
  });

  it("neutralizes motion for the in-app reduced-motion preference attribute", () => {
    const match = css.match(
      /html\[data-reduced-motion="true"\][^{]*\{([\s\S]*?)\}/,
    );
    expect(match).not.toBeNull();
    for (const declaration of neutralizedMotion) {
      expect(match![1]).toContain(declaration);
    }
  });
});
