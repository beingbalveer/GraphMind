import { cp, mkdir, rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.join(root, "dist");

await rm(dist, { recursive: true, force: true });
await mkdir(path.join(dist, "icons"), { recursive: true });

const shared = {
  bundle: true,
  target: "chrome110",
  sourcemap: false,
  logLevel: "info",
};

await build({
  ...shared,
  entryPoints: [path.join(root, "src/background.ts")],
  outfile: path.join(dist, "background.js"),
  format: "esm",
});

await build({
  ...shared,
  entryPoints: [path.join(root, "src/content.ts")],
  outfile: path.join(dist, "content.js"),
  format: "iife",
});

await build({
  ...shared,
  entryPoints: [path.join(root, "src/popup.ts")],
  outfile: path.join(dist, "popup.js"),
  format: "esm",
});

await build({
  ...shared,
  entryPoints: [path.join(root, "src/options.ts")],
  outfile: path.join(dist, "options.js"),
  format: "esm",
});

for (const file of ["manifest.json", "popup.html", "options.html"]) {
  await cp(path.join(root, file), path.join(dist, file));
}
await cp(path.join(root, "public/extension.css"), path.join(dist, "extension.css"));
await cp(path.join(root, "public/icons"), path.join(dist, "icons"), {
  recursive: true,
});

console.log(`Built GraphMind browser extension in ${dist}`);
