import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  isEditableTarget,
  useKeyboardShortcuts,
  type KeyboardShortcutsHandlers,
} from "../useKeyboardShortcuts";

function press(
  key: string,
  options: {
    target?: EventTarget;
    metaKey?: boolean;
    ctrlKey?: boolean;
    shiftKey?: boolean;
    altKey?: boolean;
  } = {},
) {
  const event = new KeyboardEvent("keydown", {
    key,
    bubbles: true,
    cancelable: true,
    metaKey: options.metaKey ?? false,
    ctrlKey: options.ctrlKey ?? false,
    shiftKey: options.shiftKey ?? false,
    altKey: options.altKey ?? false,
  });
  act(() => {
    (options.target ?? window).dispatchEvent(event);
  });
  return event;
}

function renderShortcuts(handlers: KeyboardShortcutsHandlers = {}) {
  return renderHook(() => useKeyboardShortcuts(handlers));
}

describe("useKeyboardShortcuts navigation and learning shortcuts", () => {
  it("dispatches Space, /, Mod+Q, Mod+F, Mod+R, Tab and Shift+Tab", () => {
    const handlers = {
      onOpenPrompt: vi.fn(),
      onFocusSearch: vi.fn(),
      onQuickQuiz: vi.fn(),
      onGenerateFlashcards: vi.fn(),
      onRevisionQueue: vi.fn(),
      onNextNode: vi.fn(),
      onPrevNode: vi.fn(),
    };
    renderShortcuts(handlers);

    expect(press(" ").defaultPrevented).toBe(true);
    expect(press("/").defaultPrevented).toBe(true);
    expect(press("q", { metaKey: true }).defaultPrevented).toBe(true);
    expect(press("f", { ctrlKey: true }).defaultPrevented).toBe(true);
    expect(press("r", { metaKey: true }).defaultPrevented).toBe(true);
    expect(press("Tab").defaultPrevented).toBe(true);
    expect(press("Tab", { shiftKey: true }).defaultPrevented).toBe(true);

    expect(handlers.onOpenPrompt).toHaveBeenCalledTimes(1);
    expect(handlers.onFocusSearch).toHaveBeenCalledTimes(1);
    expect(handlers.onQuickQuiz).toHaveBeenCalledTimes(1);
    expect(handlers.onGenerateFlashcards).toHaveBeenCalledTimes(1);
    expect(handlers.onRevisionQueue).toHaveBeenCalledTimes(1);
    expect(handlers.onNextNode).toHaveBeenCalledTimes(1);
    expect(handlers.onPrevNode).toHaveBeenCalledTimes(1);
  });

  it("does not hijack typing or plain keys inside inputs, textareas, contenteditable and buttons", () => {
    const handlers = {
      onOpenPrompt: vi.fn(),
      onFocusSearch: vi.fn(),
      onQuickQuiz: vi.fn(),
      onGenerateFlashcards: vi.fn(),
      onRevisionQueue: vi.fn(),
      onNextNode: vi.fn(),
      onPrevNode: vi.fn(),
    };
    renderShortcuts(handlers);

    const input = document.createElement("input");
    const textarea = document.createElement("textarea");
    const editable = document.createElement("div");
    editable.setAttribute("contenteditable", "true");
    const button = document.createElement("button");
    document.body.append(input, textarea, editable, button);
    try {
      expect(isEditableTarget(input)).toBe(true);
      expect(isEditableTarget(textarea)).toBe(true);
      expect(isEditableTarget(editable)).toBe(true);
      expect(isEditableTarget(button)).toBe(false);

      expect(press(" ", { target: input }).defaultPrevented).toBe(false);
      expect(press("/", { target: textarea }).defaultPrevented).toBe(false);
      expect(press("q", { target: input, metaKey: true }).defaultPrevented).toBe(false);
      expect(press("f", { target: textarea, ctrlKey: true }).defaultPrevented).toBe(false);
      expect(press("r", { target: editable, metaKey: true }).defaultPrevented).toBe(false);
      expect(press("Tab", { target: input }).defaultPrevented).toBe(false);
      expect(press("Tab", { target: button }).defaultPrevented).toBe(false);
      const canvasCard = document.createElement("button");
      canvasCard.setAttribute("data-canvas-node-card", "segment:a");
      document.body.append(canvasCard);
      try {
        expect(press("Tab", { target: canvasCard }).defaultPrevented).toBe(true);
      } finally {
        canvasCard.remove();
      }
      expect(press(" ", { target: button }).defaultPrevented).toBe(false);
      expect(press("/", { target: button }).defaultPrevented).toBe(false);

      expect(handlers.onOpenPrompt).not.toHaveBeenCalled();
      expect(handlers.onFocusSearch).not.toHaveBeenCalled();
      expect(handlers.onQuickQuiz).not.toHaveBeenCalled();
      expect(handlers.onGenerateFlashcards).not.toHaveBeenCalled();
      expect(handlers.onRevisionQueue).not.toHaveBeenCalled();
      expect(handlers.onNextNode).toHaveBeenCalledTimes(1);
      expect(handlers.onPrevNode).not.toHaveBeenCalled();
    } finally {
      input.remove();
      textarea.remove();
      editable.remove();
      button.remove();
    }
  });

  it("leaves the default browser action when a handler declines or is unavailable", () => {
    const onNextNode = vi.fn(() => false);
    const onQuickQuiz = vi.fn(() => false);
    renderShortcuts({ onNextNode, onQuickQuiz });

    expect(press("Tab").defaultPrevented).toBe(false);
    expect(press("q", { metaKey: true }).defaultPrevented).toBe(false);
    expect(press("f", { metaKey: true }).defaultPrevented).toBe(false);
  });

  it("preserves existing palette, sidebar and escape shortcuts", () => {
    const handlers = {
      onCommandPalette: vi.fn(),
      onToggleSidebar: vi.fn(),
      onOpenSettings: vi.fn(),
      onEscape: vi.fn(),
    };
    renderShortcuts(handlers);

    press("k", { metaKey: true });
    press("b", { ctrlKey: true });
    press(",", { metaKey: true });
    press("Escape");

    expect(handlers.onCommandPalette).toHaveBeenCalledTimes(1);
    expect(handlers.onToggleSidebar).toHaveBeenCalledTimes(1);
    expect(handlers.onOpenSettings).toHaveBeenCalledTimes(1);
    expect(handlers.onEscape).toHaveBeenCalledTimes(1);
  });
});
