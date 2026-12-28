"use client";

import { useEffect } from "react";

type ShortcutResult = boolean | void;

export interface KeyboardShortcutsHandlers {
  onPrevBranch?: () => void;
  onNextBranch?: () => void;
  onJumpToRoot?: () => void;
  onEscape?: () => void;
  onFitView?: () => void;
  onCenterActive?: () => void;
  onAutoLayout?: () => void;
  onCommandPalette?: () => void;
  onToggleSidebar?: () => void;
  onNewChat?: () => void;
  onOpenSettings?: () => void;
  /** Focus the composer for the selected node. */
  onOpenPrompt?: () => ShortcutResult;
  /** Move focus to the next/previous canvas node card. */
  onNextNode?: () => ShortcutResult;
  onPrevNode?: () => ShortcutResult;
  onQuickQuiz?: () => ShortcutResult;
  onGenerateFlashcards?: () => ShortcutResult;
  onRevisionQueue?: () => ShortcutResult;
  onFocusSearch?: () => ShortcutResult;
}

function elementFromTarget(target: EventTarget | null): HTMLElement | null {
  if (!target) return null;
  if (typeof Element !== "undefined" && target instanceof Element) {
    return target instanceof HTMLElement ? target : target.parentElement;
  }
  return null;
}

/** Typing targets keep their native text-editing behavior for every shortcut. */
export function isEditableTarget(target: EventTarget | null): boolean {
  const element = elementFromTarget(target);
  if (!element) return false;
  const tag = element.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (element.isContentEditable) return true;
  return Boolean(element.closest('[contenteditable]:not([contenteditable="false"])'));
}

/** Plain-key shortcuts must not hijack buttons, links, menus, or editors. */
export function isInteractiveTarget(target: EventTarget | null): boolean {
  if (isEditableTarget(target)) return true;
  const element = elementFromTarget(target);
  if (!element) return false;
  const tag = element.tagName;
  if (tag === "BUTTON" || tag === "A") return true;
  return Boolean(
    element.closest(
      'button, a[href], [role="button"], [role="menuitem"], [role="option"], [role="tab"], [role="switch"]',
    ),
  );
}

export function useKeyboardShortcuts({
  onPrevBranch,
  onNextBranch,
  onJumpToRoot,
  onEscape,
  onFitView,
  onCenterActive,
  onAutoLayout,
  onCommandPalette,
  onToggleSidebar,
  onNewChat,
  onOpenSettings,
  onOpenPrompt,
  onNextNode,
  onPrevNode,
  onQuickQuiz,
  onGenerateFlashcards,
  onRevisionQueue,
  onFocusSearch,
}: KeyboardShortcutsHandlers) {
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.isComposing) return;
      const isModifier = e.metaKey || e.ctrlKey;
      const key = e.key.toLowerCase();
      const editable = isEditableTarget(e.target);

      const runConditional = (
        handler: (() => ShortcutResult) | undefined,
        guard = false,
      ) => {
        if (!handler || guard) return false;
        const handled = handler();
        if (handled !== false) e.preventDefault();
        return handled !== false;
      };

      // 1. Command Palette: Cmd+K / Ctrl+K
      if (isModifier && key === "k") {
        e.preventDefault();
        onCommandPalette?.();
        return;
      }

      // 2. Toggle Sidebar: Cmd+B / Ctrl+B
      if (isModifier && key === "b") {
        e.preventDefault();
        onToggleSidebar?.();
        return;
      }

      // 3. New Chat: Cmd+Shift+O / Ctrl+Shift+O
      if (isModifier && e.shiftKey && key === "o") {
        e.preventDefault();
        onNewChat?.();
        return;
      }

      // 4. Recompute Auto-Layout: Cmd+L / Ctrl+L
      if (isModifier && key === "l") {
        e.preventDefault();
        onAutoLayout?.();
        return;
      }

      // 5. Previous Branch: Cmd+[ / Ctrl+[
      if (isModifier && e.key === "[") {
        e.preventDefault();
        onPrevBranch?.();
        return;
      }

      // 6. Next Branch: Cmd+] / Ctrl+]
      if (isModifier && e.key === "]") {
        e.preventDefault();
        onNextBranch?.();
        return;
      }

      // 7. Jump to Root / Top: Cmd+Shift+Up / Ctrl+Shift+Up
      if (isModifier && e.shiftKey && e.key === "ArrowUp") {
        e.preventDefault();
        onJumpToRoot?.();
        return;
      }

      // 8. Fit View on Canvas: Cmd+0 / Ctrl+0
      if (isModifier && e.key === "0") {
        e.preventDefault();
        onFitView?.();
        return;
      }

      // 9. Center on Active Node: Cmd+. / Ctrl+.
      if (isModifier && e.key === ".") {
        e.preventDefault();
        onCenterActive?.();
        return;
      }

      // 10. Settings: Cmd+, / Ctrl+,
      if (isModifier && e.key === ",") {
        e.preventDefault();
        onOpenSettings?.();
        return;
      }

      // New modifier shortcuts never hijack typing in an editor.
      if (isModifier && !e.shiftKey && !e.altKey) {
        if (key === "q") {
          if (runConditional(onQuickQuiz, editable)) return;
          if (editable) return;
        } else if (key === "f") {
          if (runConditional(onGenerateFlashcards, editable)) return;
          if (editable) return;
        } else if (key === "r") {
          if (runConditional(onRevisionQueue, editable)) return;
          if (editable) return;
        }
      }

      // 11. Escape: Close palette / drawer / side branch
      if (e.key === "Escape") {
        onEscape?.();
        return;
      }

      if (e.altKey) return;

      // 12. Focus search: /
      if (e.key === "/" && !isModifier && !e.shiftKey) {
        if (runConditional(onFocusSearch, isInteractiveTarget(e.target))) return;
        return;
      }

      // 13. Open prompt: Space
      if ((e.key === " " || e.key === "Spacebar") && !isModifier) {
        if (runConditional(onOpenPrompt, isInteractiveTarget(e.target))) return;
        return;
      }

      // 14. Graph node traversal: Tab / Shift+Tab
      if (e.key === "Tab" && !isModifier) {
        if (editable) return;
        const targetElement = elementFromTarget(e.target);
        const onCanvasCard = Boolean(
          targetElement?.closest("[data-canvas-node-card]"),
        );
        if (!onCanvasCard && isInteractiveTarget(e.target)) return;
        const handler = e.shiftKey ? onPrevNode : onNextNode;
        runConditional(handler);
        return;
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [
    onPrevBranch,
    onNextBranch,
    onJumpToRoot,
    onEscape,
    onFitView,
    onCenterActive,
    onAutoLayout,
    onCommandPalette,
    onToggleSidebar,
    onNewChat,
    onOpenSettings,
    onOpenPrompt,
    onNextNode,
    onPrevNode,
    onQuickQuiz,
    onGenerateFlashcards,
    onRevisionQueue,
    onFocusSearch,
  ]);
}
