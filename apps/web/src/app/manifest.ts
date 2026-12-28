import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "GraphMind — AI-Native Knowledge Workspace",
    short_name: "GraphMind",
    description:
      "Graph-first workspace where conversations branch into structured knowledge maps.",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#fbfbfb",
    theme_color: "#0f172a",
    icons: [
      {
        src: "/icon.svg",
        sizes: "any",
        type: "image/svg+xml",
        purpose: "any",
      },
      {
        src: "/icon.svg",
        sizes: "any",
        type: "image/svg+xml",
        purpose: "maskable",
      },
    ],
  };
}
