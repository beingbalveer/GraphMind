/** Shared keyboard shortcut catalog for the global hook and Settings. */
export interface ShortcutDefinition {
  id: string;
  label: string;
  description: string;
  combo: string;
}

export const SHORTCUT_CATALOG: ShortcutDefinition[] = [
  {
    id: "command-palette",
    label: "Command palette",
    description: "Search commands and conversations.",
    combo: "⌘K / Ctrl+K",
  },
  {
    id: "focus-search",
    label: "Focus search",
    description: "Open the command palette with the search input focused.",
    combo: "/",
  },
  {
    id: "open-prompt",
    label: "Open prompt",
    description: "Focus the composer for the selected node.",
    combo: "Space",
  },
  {
    id: "next-node",
    label: "Next graph node",
    description: "Move keyboard focus to the next node on the canvas.",
    combo: "Tab",
  },
  {
    id: "prev-node",
    label: "Previous graph node",
    description: "Move keyboard focus to the previous node on the canvas.",
    combo: "Shift+Tab",
  },
  {
    id: "quick-quiz",
    label: "Quick quiz",
    description: "Start an active-recall quiz on the selected node.",
    combo: "⌘Q / Ctrl+Q",
  },
  {
    id: "generate-flashcards",
    label: "Generate flashcards",
    description: "Open flashcards for the selected or nearest assistant response.",
    combo: "⌘F / Ctrl+F",
  },
  {
    id: "revision-queue",
    label: "Revision queue",
    description: "Review saved flashcards from across the workspace.",
    combo: "⌘R / Ctrl+R",
  },
  {
    id: "previous-branch",
    label: "Previous branch",
    description: "Jump to the previous sibling branch.",
    combo: "⌘[ / Ctrl+[",
  },
  {
    id: "next-branch",
    label: "Next branch",
    description: "Jump to the next sibling branch.",
    combo: "⌘] / Ctrl+]",
  },
  {
    id: "jump-to-root",
    label: "Jump to root",
    description: "Return to the first message in the conversation.",
    combo: "⌘⇧↑ / Ctrl+Shift+↑",
  },
  {
    id: "fit-view",
    label: "Fit canvas",
    description: "Fit all canvas nodes in view.",
    combo: "⌘0 / Ctrl+0",
  },
  {
    id: "center-active",
    label: "Center active node",
    description: "Center the canvas on the selected node.",
    combo: "⌘. / Ctrl+.",
  },
  {
    id: "auto-layout",
    label: "Auto layout",
    description: "Recompute the canvas node layout.",
    combo: "⌘L / Ctrl+L",
  },
  {
    id: "toggle-sidebar",
    label: "Toggle sidebar",
    description: "Show or hide the conversation sidebar.",
    combo: "⌘B / Ctrl+B",
  },
  {
    id: "new-chat",
    label: "New chat",
    description: "Start a new conversation.",
    combo: "⌘⇧O / Ctrl+Shift+O",
  },
  {
    id: "open-settings",
    label: "Open settings",
    description: "Open this settings page.",
    combo: "⌘, / Ctrl+,",
  },
];
