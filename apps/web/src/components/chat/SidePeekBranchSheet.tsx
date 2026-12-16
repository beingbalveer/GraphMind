"use client";

import React, { useState, useRef, useEffect, useMemo, useCallback } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  GitBranch,
  CornerDownLeft,
  Loader2,
  Plus,
  Pin,
  PinOff,
  Pencil,
  Trash2,
  MoreVertical,
  Lightbulb,
  Code2,
  Scale,
  AlertTriangle,
} from "lucide-react";
import {
  ConversationTree,
  TreeNode,
  getAncestorPath,
  getBranchLinearLeafNode,
  getSiblingSubBranches,
} from "@graphmind/shared";

import { Button } from "@/components/ui/button";
import { Drawer } from "@/components/ui/drawer";
import { CopyButton } from "@/components/ui/copy-button";
import { DropdownMenu } from "@/components/ui/dropdown-menu";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ChatMessage } from "./ChatMessage";
import type { FlashcardGenerationConfig } from "@/lib/flashcardApi";
import type { QuizGenerationConfig } from "@/lib/quizApi";
import type {
  CreateAnnotationInput,
  NodeAnnotation,
  ReexplainAngle,
  UpdateAnnotationInput,
} from "@/lib/annotationApi";
import type {
  ChallengeGenerationConfig,
  CodeChallenge,
} from "@/lib/challengeApi";

export interface SidePeekEntry {
  nodeId: string;
  excerpt?: string;
}

export interface SiblingTab {
  id: string;
  rootId: string;
  leafId: string;
  title: string;
  prompt: string;
  pinned?: boolean;
}

interface SidePeekBranchSheetProps {
  tree: ConversationTree | null;
  isOpen: boolean;
  /** Whether to render the invisible full-screen dismiss backdrop (defaults to true in linear chat, false in canvas). */
  hasBackdrop?: boolean;
  historyStack: SidePeekEntry[];
  historyIndex: number;
  isStreaming?: boolean;
  streamingNodeId?: string | null;
  onClose: () => void;
  onNavigateBack: () => void;
  onNavigateForward: () => void;
  onPushBranch: (nodeId: string, excerpt?: string) => void;
  onOpenBranch?: (nodeId: string, excerpt?: string) => void;
  onPromoteToPrimary: (nodeId: string) => void;
  onSendMessage: (prompt: string, parentNodeId: string) => void;
  onSendNewSiblingBranch?: (prompt: string, parentNodeId: string, highlightedContext: string) => void;
  onSelectSiblingTab?: (leafId: string) => void;
  onDeleteBranch?: (rootNodeId: string) => void;
  onRenameBranch?: (rootNodeId: string, newTitle: string) => void;
  onTogglePinBranch?: (rootNodeId: string, pinned: boolean) => void;
  onExploreBranch?: (parentNodeId: string, highlightedText: string) => void;
  onRegenerate?: (nodeId: string) => void;
  onEditUserMessage?: (userNodeId: string, newContent: string) => void;
  onSwitchBranch?: (nodeId: string) => void;
  onRateResponse?: (nodeId: string, rating: "up" | "down" | null) => void;
  onPromoteToRoadmap?: (nodeId: string) => void;
  isPromotableNode?: (nodeId: string) => boolean;
  workspaceId?: string;
  flashcardGenerationConfig?: FlashcardGenerationConfig;
  annotationsByNode?: Record<string, NodeAnnotation[]>;
  onCreateAnnotation?: (
    nodeId: string,
    input: CreateAnnotationInput
  ) => Promise<void> | void;
  onUpdateAnnotation?: (
    nodeId: string,
    annotationId: string,
    input: UpdateAnnotationInput
  ) => Promise<void> | void;
  onDeleteAnnotation?: (
    nodeId: string,
    annotationId: string
  ) => Promise<void> | void;
  onReexplain?: (
    nodeId: string,
    angle: ReexplainAngle
  ) => Promise<string | null | void> | string | null | void;
  reexplainState?: { nodeId: string; angle: ReexplainAngle } | null;
  reexplainError?: { nodeId: string; message: string } | null;
  quizGenerationConfig?: QuizGenerationConfig;
  challengeGenerationConfig?: ChallengeGenerationConfig;
  onChallengeCreated?: (challenge: CodeChallenge) => void;
}

/**
 * Derive clean context/intent tab titles (e.g., "Explain", "Code", "Compare")
 * from the branch root's prompt, custom metadata title, or highlighted context.
 */
function deriveTabTitle(
  rootNode: TreeNode | null | undefined,
  siblingCount: number,
  fallbackContext?: string | null
): string {
  if (!rootNode) return fallbackContext || "Branch";

  // 1. Explicit user rename or metadata title
  if (typeof rootNode.metadata?.title === "string" && rootNode.metadata.title.trim()) {
    return rootNode.metadata.title.trim();
  }

  // 2. If it is a single isolated branch and has a distinct highlightedContext
  if (siblingCount === 1) {
    if (rootNode.highlightedContext?.trim()) {
      return rootNode.highlightedContext.trim();
    }
    if (fallbackContext?.trim()) {
      return fallbackContext.trim();
    }
  }

  // 3. For sibling branches or when content is available, derive from user prompt intent
  const content = rootNode.content?.trim() || "";
  if (content) {
    // "Explain ..." pattern
    if (/^Explain\s+"[^"]+"\s+in\s+concise/i.test(content) || /^explain\b/i.test(content)) {
      return "Explain";
    }
    // "Code ..." pattern
    if (/^(show\s+)?code\b/i.test(content) || /^write\s+(the\s+)?code\b/i.test(content)) {
      return "Code";
    }
    // "Compare ..." pattern
    if (/^(compare|comparison)\b/i.test(content)) {
      return "Compare";
    }
    // "Benchmark / Performance" pattern
    if (/^(benchmark|benchmarks|performance)\b/i.test(content)) {
      return "Benchmarks";
    }
    // "Summary" pattern
    if (/^(summarize|summary)\b/i.test(content)) {
      return "Summary";
    }

    // Direct short prompt or first key phrase (clean quotes/markdown)
    const firstLine = content.split("\n")[0].replace(/^[#>\s*-]+/, "").trim();
    const clean = firstLine.replace(/^["'`]+|["'`]+$/g, "").trim();

    if (clean.length <= 18) {
      return clean.charAt(0).toUpperCase() + clean.slice(1);
    }

    const words = clean.split(/\s+/);
    let title = "";
    for (const w of words) {
      if ((title + " " + w).trim().length > 18) break;
      title = (title + " " + w).trim();
    }
    if (title) {
      return title.charAt(0).toUpperCase() + title.slice(1);
    }
  }

  // 4. Fallback to highlighted context or fallbackContext
  if (rootNode.highlightedContext?.trim()) {
    return rootNode.highlightedContext.trim();
  }
  if (fallbackContext?.trim()) {
    return fallbackContext.trim();
  }

  return "Branch";
}

export function SidePeekBranchSheet({
  tree,
  isOpen,
  hasBackdrop = true,
  historyStack = [],
  historyIndex = 0,
  isStreaming = false,
  streamingNodeId = null,
  onClose,
  onNavigateBack,
  onNavigateForward,
  onPushBranch,
  onOpenBranch: _onOpenBranch,
  onPromoteToPrimary,
  onSendMessage,
  onSendNewSiblingBranch,
  onSelectSiblingTab,
  onDeleteBranch,
  onRenameBranch,
  onTogglePinBranch,
  onExploreBranch,
  onRegenerate,
  onEditUserMessage,
  onSwitchBranch,
  onRateResponse,
  onPromoteToRoadmap,
  isPromotableNode,
  workspaceId,
  flashcardGenerationConfig,
  annotationsByNode,
  onCreateAnnotation,
  onUpdateAnnotation,
  onDeleteAnnotation,
  onReexplain,
  reexplainState,
  reexplainError,
  quizGenerationConfig,
  challengeGenerationConfig,
  onChallengeCreated,
}: SidePeekBranchSheetProps) {
  const [inputPrompt, setInputPrompt] = useState("");
  const [isDraftingNewTab, setIsDraftingNewTab] = useState(false);
  const [openMenuTabId, setOpenMenuTabId] = useState<string | null>(null);
  const [renamingTabId, setRenamingTabId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [deletingTab, setDeletingTab] = useState<SiblingTab | null>(null);
  const renameInputRef = useRef<HTMLInputElement>(null);

  const scrollRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const prevNodeIdRef = useRef<string | null>(null);
  const scrollPositionsRef = useRef<Record<string, number>>({});

  // Keep the active content mounted briefly after close so cached branch state
  // remains available during the drawer's exit lifecycle.
  const [isMounted, setIsMounted] = useState(isOpen);

  // Cache last active entry so content stays rendered while sliding out
  const [cachedEntry, setCachedEntry] = useState<SidePeekEntry | null>(null);

  const activeEntry = historyStack[historyIndex] || null;

  useEffect(() => {
    if (activeEntry) {
      setCachedEntry(activeEntry);
      setIsDraftingNewTab(false);
    }
  }, [activeEntry]);

  useEffect(() => {
    let timeout: NodeJS.Timeout;
    if (isOpen) {
      setIsMounted(true);
    } else {
      timeout = setTimeout(() => {
        setIsMounted(false);
      }, 220);
    }
    return () => clearTimeout(timeout);
  }, [isOpen]);

  const currentEntry = (isOpen && historyStack.length > 0)
    ? (historyStack[historyIndex] || historyStack[historyStack.length - 1] || null)
    : cachedEntry;
  const currentNodeId = currentEntry?.nodeId || null;

  const canGoBack = historyIndex > 0;
  const canGoForward = historyIndex < historyStack.length - 1;

  // Resolve active linear leaf for the current entry
  const activeLeafNodeId = useMemo(() => {
    if (!tree || !currentNodeId || !tree.nodes[currentNodeId]) return currentNodeId;
    return getBranchLinearLeafNode(tree, currentNodeId).id;
  }, [tree, currentNodeId]);

  // Compute the full ancestor path to the active leaf node
  const activeLineage: TreeNode[] = useMemo(() => {
    if (!tree || !activeLeafNodeId || !tree.nodes[activeLeafNodeId]) return [];
    return getAncestorPath(tree, activeLeafNodeId);
  }, [tree, activeLeafNodeId]);

  // Isolate branch root index and context based on active history level
  const { branchRootIndex, activeBranchRoot, parentNodeId, siblingMatchContext, displayContext } = useMemo(() => {
    if (!tree || activeLineage.length === 0) {
      return {
        branchRootIndex: 0,
        activeBranchRoot: null,
        parentNodeId: null,
        siblingMatchContext: null,
        displayContext: currentEntry?.excerpt || "Topic",
      };
    }

    // Determine the minimum lineage index for the current branch:
    // If we navigated here from a parent history entry, this branch must start AFTER that parent.
    let minSearchIndex = 0;
    if (historyIndex > 0 && historyStack[historyIndex - 1]) {
      const parentHistoryNodeId = historyStack[historyIndex - 1].nodeId;
      const parentIdx = activeLineage.findIndex((n) => n.id === parentHistoryNodeId);
      if (parentIdx !== -1) {
        minSearchIndex = parentIdx + 1;
      } else {
        // If the exact leaf ID wasn't directly in activeLineage, find ancestor intersection
        const parentAncestors = getAncestorPath(tree, parentHistoryNodeId);
        const parentAncestorIds = new Set(parentAncestors.map((n) => n.id));
        for (let i = activeLineage.length - 1; i >= 0; i--) {
          if (parentAncestorIds.has(activeLineage[i].id)) {
            minSearchIndex = i + 1;
            break;
          }
        }
      }
    }

    let rootIndex = 0;
    let rootNode: TreeNode | null = null;
    let pNodeId: string | null = null;
    let matchCtx: string | null = null;

    // 1. Search backwards in [minSearchIndex, activeLineage.length - 1] for highlightedContext
    for (let i = activeLineage.length - 1; i >= minSearchIndex; i--) {
      if (activeLineage[i].highlightedContext) {
        rootIndex = i;
        rootNode = activeLineage[i];
        pNodeId = rootNode.parentId || (i > 0 ? activeLineage[i - 1].id : null);
        matchCtx = rootNode.highlightedContext || null;
        break;
      }
    }

    // 2. If no highlightedContext in range, but minSearchIndex > 0
    if (!matchCtx && minSearchIndex > 0 && minSearchIndex < activeLineage.length) {
      rootIndex = minSearchIndex;
      rootNode = activeLineage[minSearchIndex];
      pNodeId = rootNode.parentId || activeLineage[minSearchIndex - 1].id;
      matchCtx = rootNode.highlightedContext || currentEntry?.excerpt || null;
    }

    // 3. Fallback when minSearchIndex === 0: scan whole lineage backwards
    if (!matchCtx && minSearchIndex === 0) {
      for (let i = activeLineage.length - 1; i >= 0; i--) {
        if (activeLineage[i].highlightedContext) {
          rootIndex = i;
          rootNode = activeLineage[i];
          pNodeId = rootNode.parentId || (i > 0 ? activeLineage[i - 1].id : null);
          matchCtx = rootNode.highlightedContext || null;
          break;
        }
      }
    }

    if (!rootNode) {
      rootNode = activeLineage[0];
      pNodeId = null;
    }

    const dispCtx =
      matchCtx ||
      currentEntry?.excerpt ||
      (rootNode ? rootNode.content.slice(0, 32) + "…" : "Topic");

    return {
      branchRootIndex: rootIndex,
      activeBranchRoot: rootNode,
      parentNodeId: pNodeId,
      siblingMatchContext: matchCtx,
      displayContext: dispCtx,
    };
  }, [tree, activeLineage, historyStack, historyIndex, currentEntry]);

  // Display only the messages belonging to this branch
  const branchMessages: TreeNode[] = useMemo(() => {
    if (branchRootIndex === -1 || activeLineage.length === 0) return activeLineage;
    return activeLineage.slice(branchRootIndex);
  }, [activeLineage, branchRootIndex]);

  // Discover all sibling sub-branches stemming from the same parent context
  const siblingTabs: SiblingTab[] = useMemo(() => {
    const singleTabTitle = deriveTabTitle(activeBranchRoot, 1, currentEntry?.excerpt);
    const isPinned = Boolean(activeBranchRoot?.metadata?.pinned);

    if (!tree || !parentNodeId) {
      return [
        {
          id: activeLeafNodeId || currentNodeId || "tab-1",
          rootId: activeBranchRoot?.id || currentNodeId || "root-1",
          leafId: activeLeafNodeId || currentNodeId || "leaf-1",
          title: singleTabTitle,
          prompt: activeBranchRoot?.content || singleTabTitle,
          pinned: isPinned,
        },
      ];
    }

    const siblingRoots = getSiblingSubBranches(tree, parentNodeId, siblingMatchContext);
    if (siblingRoots.length === 0) {
      return [
        {
          id: activeLeafNodeId || currentNodeId || "tab-1",
          rootId: activeBranchRoot?.id || currentNodeId || "root-1",
          leafId: activeLeafNodeId || currentNodeId || "leaf-1",
          title: singleTabTitle,
          prompt: activeBranchRoot?.content || singleTabTitle,
          pinned: isPinned,
        },
      ];
    }

    return siblingRoots.map((rootNode) => {
      const linearLeaf = getBranchLinearLeafNode(tree, rootNode.id);
      const isTabPinned = Boolean(rootNode.metadata?.pinned);
      const tabTitle = deriveTabTitle(rootNode, siblingRoots.length, currentEntry?.excerpt);

      return {
        id: rootNode.id,
        rootId: rootNode.id,
        leafId: linearLeaf.id,
        title: tabTitle,
        prompt: rootNode.content,
        pinned: isTabPinned,
      };
    });
  }, [tree, parentNodeId, siblingMatchContext, activeBranchRoot, activeLeafNodeId, currentNodeId, currentEntry]);

  // Tab Rename Handlers
  const startRename = useCallback((tab: SiblingTab) => {
    setRenamingTabId(tab.id);
    setRenameValue(tab.title);
    setTimeout(() => renameInputRef.current?.focus(), 50);
  }, []);

  const commitRename = useCallback(() => {
    if (!renamingTabId || !renameValue.trim()) {
      setRenamingTabId(null);
      return;
    }
    onRenameBranch?.(renamingTabId, renameValue.trim());
    setRenamingTabId(null);
  }, [renamingTabId, renameValue, onRenameBranch]);

  // Tab Switching
  const handleSelectTab = useCallback(
    (leafId: string) => {
      if (scrollRef.current && currentNodeId) {
        scrollPositionsRef.current[currentNodeId] = scrollRef.current.scrollTop;
      }
      setIsDraftingNewTab(false);
      onSelectSiblingTab?.(leafId);
    },
    [currentNodeId, onSelectSiblingTab]
  );

  const handleStartNewTab = useCallback(() => {
    if (scrollRef.current && currentNodeId) {
      scrollPositionsRef.current[currentNodeId] = scrollRef.current.scrollTop;
    }
    setIsDraftingNewTab(true);
    setInputPrompt("");
    setTimeout(() => inputRef.current?.focus(), 50);
  }, [currentNodeId]);

  // Quick Starter Prompts
  const handleQuickPrompt = (template: string) => {
    if (!parentNodeId || isStreaming) return;
    const prompt = template.replace("{topic}", displayContext);
    onSendNewSiblingBranch?.(prompt, parentNodeId, displayContext);
    setIsDraftingNewTab(false);
    setInputPrompt("");
  };

  const starterTemplates = [
    {
      icon: Lightbulb,
      title: "Deep Dive",
      desc: "Detailed explanation with core principles",
      prompt: `Explain the deep architectural principles of "${displayContext}" in detail.`,
    },
    {
      icon: Code2,
      title: "Code Example",
      desc: "Practical implementation with code snippets",
      prompt: `Provide a clear, production-ready code example demonstrating "${displayContext}".`,
    },
    {
      icon: Scale,
      title: "Trade-offs & Alternatives",
      desc: "Compare pros, cons, and alternatives",
      prompt: `What are the key trade-offs, pros/cons, and alternatives for "${displayContext}"?`,
    },
    {
      icon: AlertTriangle,
      title: "Edge Cases & Pitfalls",
      desc: "Common bugs and production gotchas",
      prompt: `What are the common pitfalls, edge cases, and mistakes when dealing with "${displayContext}"?`,
    },
  ];

  const handleReexplain = useCallback(
    async (nodeId: string, angle: ReexplainAngle) => {
      const createdId = await onReexplain?.(nodeId, angle);
      if (typeof createdId === "string" && createdId) {
        onPushBranch(createdId, `Re-explained: ${angle.replace("_", " ")}`);
      }
      return createdId;
    },
    [onReexplain, onPushBranch],
  );

  // Auto-scroll on new tokens or branch switch
  useEffect(() => {
    if (!scrollRef.current) return;
    const isNewNode = prevNodeIdRef.current !== currentNodeId;
    prevNodeIdRef.current = currentNodeId;

    if (isNewNode) {
      if (currentNodeId && scrollPositionsRef.current[currentNodeId] !== undefined) {
        scrollRef.current.scrollTop = scrollPositionsRef.current[currentNodeId];
      } else {
        scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
      }
    } else if (isStreaming && bottomRef.current) {
      bottomRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [branchMessages, isStreaming, currentNodeId]);

  // Keyboard navigation shortcuts: ⌘[ / ⌘] to go back/forward.
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "[") {
        e.preventDefault();
        if (canGoBack) onNavigateBack();
      } else if ((e.metaKey || e.ctrlKey) && e.key === "]") {
        e.preventDefault();
        if (canGoForward) onNavigateForward();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, canGoBack, canGoForward, onNavigateBack, onNavigateForward]);

  if (!isMounted || !currentEntry || !currentNodeId) return null;

  const fullText = branchMessages
    .map((m) => `${m.role === "user" ? "### You" : "### AI"}:\n${m.content}`)
    .join("\n\n---\n\n");

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!inputPrompt.trim() || isStreaming) return;

    if (isDraftingNewTab) {
      if (parentNodeId) {
        onSendNewSiblingBranch?.(inputPrompt.trim(), parentNodeId, displayContext);
        setIsDraftingNewTab(false);
      }
    } else if (activeLeafNodeId) {
      onSendMessage(inputPrompt.trim(), activeLeafNodeId);
    }
    setInputPrompt("");
  };

  return (
    <>
      {isMounted && (
      <Drawer
        isOpen={isOpen}
        onClose={onClose}
        hasBackdrop={hasBackdrop}
        title={displayContext}
        icon={<GitBranch className="size-4" />}
        headerActions={(
          <>
            {/* Branch history navigation */}
          <div className="flex items-center space-x-1 shrink-0">
            <Button
              variant="ghost"
              size="icon-sm"
              disabled={!canGoBack}
              onClick={onNavigateBack}
              className="h-7 w-7 text-muted-foreground hover:text-foreground disabled:opacity-30 cursor-pointer"
              title="Go back (⌘[)"
            >
              <ChevronLeft className="w-4 h-4" />
            </Button>

            <Button
              variant="ghost"
              size="icon-sm"
              disabled={!canGoForward}
              onClick={onNavigateForward}
              className="h-7 w-7 text-muted-foreground hover:text-foreground disabled:opacity-30 cursor-pointer"
              title="Go forward (⌘])"
            >
              <ChevronRight className="w-4 h-4" />
            </Button>

            {/* Depth Counter Badge */}
            {historyStack.length > 1 && (
              <span className="text-2xs font-mono text-foreground-muted px-1.5 py-0.5 rounded-md bg-background-secondary border border-border-subtle ml-0.5">
                {historyIndex + 1}/{historyStack.length}
              </span>
            )}
          </div>

            <CopyButton
              text={fullText}
              title="Copy branch conversation"
            />

            {/* Promote to Primary Chat Button */}
            <Button
              variant="ghost"
              size="icon-sm"
              disabled={!activeLeafNodeId || isDraftingNewTab}
              onClick={() => {
                if (activeLeafNodeId) onPromoteToPrimary(activeLeafNodeId);
              }}
              className="h-7 w-7 text-muted-foreground hover:text-foreground hover:bg-muted disabled:opacity-30 cursor-pointer"
              title="Make this the primary chat (Open full view)"
            >
              <Maximize2 className="w-3.5 h-3.5" />
            </Button>

          </>
        )}
        className="select-text"
      >
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">

        {/* Sub-Header Sibling Sub-Branch Tabs Bar (Material Design M3) */}
        <div className="h-10 px-2 sm:px-3 border-b border-border-subtle flex items-center justify-between shrink-0 bg-surface select-none overflow-x-auto no-scrollbar">
          <div className="flex items-center h-full space-x-0.5 min-w-0 pr-2">
            {siblingTabs.map((tab) => {
              const isActive = !isDraftingNewTab && (tab.leafId === activeLeafNodeId || tab.rootId === currentNodeId);
              const isRenaming = renamingTabId === tab.id;

              return (
                <div
                  key={tab.id}
                  onClick={() => !isRenaming && handleSelectTab(tab.leafId)}
                  className={`group relative flex items-center space-x-1.5 px-3 h-full text-xs transition-colors cursor-pointer select-none shrink-0 rounded-t-md ${
                    isActive
                      ? "text-foreground font-semibold"
                      : "text-foreground-muted hover:text-foreground hover:bg-surface-hover font-medium"
                  }`}
                  title={tab.prompt || tab.title}
                >
                  {tab.pinned && (
                    <Pin className="w-3 h-3 text-success shrink-0 fill-success/20" />
                  )}

                  {isRenaming ? (
                    <input
                      ref={renameInputRef}
                      type="text"
                      value={renameValue}
                      onChange={(e) => setRenameValue(e.target.value)}
                      onBlur={commitRename}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          commitRename();
                        }
                        if (e.key === "Escape") {
                          e.preventDefault();
                          setRenamingTabId(null);
                        }
                      }}
                      onClick={(e) => e.stopPropagation()}
                      className="bg-surface border border-border rounded px-1.5 py-0.5 text-xs text-foreground outline-none max-w-[100px]"
                    />
                  ) : (
                    <span className="truncate max-w-[120px]">{tab.title}</span>
                  )}

                  {/* Context menu for tab actions */}
                  {!isRenaming && (
                    <div
                      className={`flex items-center justify-center transition-opacity shrink-0 ${
                        openMenuTabId === tab.id
                          ? "opacity-100"
                          : "opacity-0 group-hover:opacity-100 focus-within:opacity-100"
                      }`}
                      onClick={(e) => e.stopPropagation()}
                    >
                      <DropdownMenu
                        align="right"
                        onOpenChange={(isOpen) => setOpenMenuTabId(isOpen ? tab.id : null)}
                        trigger={
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon-sm"
                            aria-label="Side branch tab options"
                            className="shrink-0 text-foreground-muted hover:text-foreground"
                          >
                            <MoreVertical className="w-3 h-3" />
                          </Button>
                        }
                        items={[
                          {
                            label: tab.pinned ? "Unpin" : "Pin",
                            icon: tab.pinned ? (
                              <PinOff className="w-3.5 h-3.5" />
                            ) : (
                              <Pin className="w-3.5 h-3.5" />
                            ),
                            onClick: () => onTogglePinBranch?.(tab.rootId, !tab.pinned),
                          },
                          {
                            label: "Rename",
                            icon: <Pencil className="w-3.5 h-3.5" />,
                            onClick: () => startRename(tab),
                          },
                          {
                            label: "Delete",
                            icon: <Trash2 className="w-3.5 h-3.5" />,
                            variant: "destructive",
                            onClick: () => setDeletingTab(tab),
                          },
                        ]}
                      />
                    </div>
                  )}

                  {/* Material Active Indicator Bar */}
                  {isActive && (
                    <span className="absolute bottom-0 inset-x-1 h-[2.5px] bg-foreground rounded-t-full transition-all duration-200" />
                  )}
                </div>
              );
            })}

            {/* Active Draft Tab Indicator */}
            {isDraftingNewTab && (
              <div className="group relative flex items-center space-x-1.5 px-3 h-full text-xs font-semibold text-foreground select-none shrink-0 rounded-t-md">
                <Plus className="w-3 h-3 text-foreground-muted shrink-0" />
                <span className="truncate max-w-[120px]">New tab</span>
                <span className="absolute bottom-0 inset-x-1 h-[2.5px] bg-foreground rounded-t-full transition-all duration-200" />
              </div>
            )}

            {/* Plus Button: Add New Sibling Sub-Branch Tab */}
            <Button
              type="button"
              variant={isDraftingNewTab ? "default" : "ghost"}
              size="icon-sm"
              onClick={handleStartNewTab}
              className="rounded-full shrink-0 ml-1"
              title="Create new sub-branch exploration on this topic"
              aria-label="Create new sub-branch exploration on this topic"
            >
              <Plus className="w-3.5 h-3.5" />
            </Button>
          </div>
        </div>

        {/* Messages Scroll Area or New Tab Starter View */}
        <div
          ref={scrollRef}
          className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5 space-y-2 bg-surface"
        >
          {isDraftingNewTab ? (
            /* Blank Draft Tab Starter View */
            <div className="flex-1 flex flex-col justify-center max-w-xl mx-auto py-6 space-y-4 animate-in fade-in duration-150">
              <div className="rounded-2xl border border-border bg-surface-secondary/40 p-4 shadow-2xs space-y-3.5">
                <div className="flex items-center justify-between border-b border-border/80 pb-2.5">
                  <h3 className="text-xs font-semibold text-foreground">
                    Explore &ldquo;{displayContext}&rdquo;
                  </h3>
                  <span className="text-2xs text-muted-foreground font-medium">Quick Starters</span>
                </div>

                {/* 2-Column Quick Starter Grid */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {starterTemplates.map((item, idx) => {
                    const Icon = item.icon;
                    return (
                      <Button
                        key={idx}
                        type="button"
                        variant="ghost"
                        onClick={() => handleQuickPrompt(item.prompt)}
                        className="p-2.5 h-auto rounded-xl border border-border bg-surface hover:bg-surface-hover text-left flex flex-col items-start justify-start w-full group cursor-pointer shadow-2xs font-normal"
                      >
                        <div className="flex items-center space-x-2 mb-1 w-full">
                          <div className="p-1 rounded bg-muted text-foreground group-hover:text-foreground">
                            <Icon className="w-3 h-3" />
                          </div>
                          <h4 className="text-xs font-semibold text-foreground leading-snug truncate">
                            {item.title}
                          </h4>
                        </div>
                        <p className="text-2xs text-muted-foreground line-clamp-2 leading-relaxed text-left">
                          {item.desc}
                        </p>
                      </Button>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-1">
              {(() => {
                const lastUserIndex = branchMessages.map((m) => m.role).lastIndexOf("user");
                const lastAssistantIndex = branchMessages.map((m) => m.role).lastIndexOf("assistant");

                return branchMessages.map((msg, index) => {
                  const isLastAssistant =
                    index === branchMessages.length - 1 &&
                    msg.role === "assistant" &&
                    isStreaming &&
                    msg.id === streamingNodeId;

                  return (
                    <ChatMessage
                      key={msg.id}
                      workspaceId={workspaceId}
                      flashcardGenerationConfig={flashcardGenerationConfig}
                      quizGenerationConfig={quizGenerationConfig}
                      challengeGenerationConfig={challengeGenerationConfig}
                      onChallengeCreated={onChallengeCreated}
                      message={{
                        ...msg,
                        isStreaming: isLastAssistant,
                      }}
                      tree={tree}
                      isLastUserMessage={index === lastUserIndex}
                      isLastAssistantMessage={index === lastAssistantIndex}
                      onRegenerate={onRegenerate}
                      onEditUserMessage={onEditUserMessage}
                      onSwitchBranch={onSwitchBranch}
                      onExploreBranch={onExploreBranch}
                      onOpenSideBranch={(childLeafId, excerpt) => {
                        onPushBranch(childLeafId, excerpt);
                      }}
                      onRateResponse={onRateResponse}
                      annotations={annotationsByNode?.[msg.id] ?? []}
                      onCreateAnnotation={onCreateAnnotation}
                      onUpdateAnnotation={onUpdateAnnotation}
                      onDeleteAnnotation={onDeleteAnnotation}
                      onReexplain={onReexplain ? handleReexplain : undefined}
                      isReexplaining={reexplainState?.nodeId === msg.id}
                      reexplainError={
                        reexplainError?.nodeId === msg.id
                          ? reexplainError.message
                          : null
                      }
                      onPromoteToRoadmap={
                        msg.role === "assistant" && isPromotableNode?.(msg.id)
                          ? onPromoteToRoadmap
                          : undefined
                      }
                    />
                  );
                });
              })()}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Interactive In-Sheet Chat Input Bar */}
        <div className="p-3 sm:p-4 border-t border-border bg-surface shrink-0">
          <form onSubmit={handleSubmit} className="relative flex items-center">
            <input
              ref={inputRef}
              type="text"
              value={inputPrompt}
              onChange={(e) => setInputPrompt(e.target.value)}
              placeholder={
                isDraftingNewTab
                  ? `Ask a new question about "${displayContext}"...`
                  : `Reply to "${displayContext}"...`
              }
              disabled={isStreaming}
              className="w-full pl-3.5 pr-10 py-2.5 rounded-xl border border-border bg-surface text-xs sm:text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 shadow-2xs disabled:bg-muted transition-all"
            />
            <Button
              type="submit"
              size="icon-sm"
              disabled={!inputPrompt.trim() || isStreaming}
              className="absolute right-1.5 shadow-2xs"
              title={isDraftingNewTab ? "Start new branch exploration" : "Send follow-up in this branch"}
              aria-label={isDraftingNewTab ? "Start new branch exploration" : "Send follow-up in this branch"}
            >
              {isStreaming ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <CornerDownLeft className="w-3.5 h-3.5" />
              )}
            </Button>
          </form>
        </div>
        </div>
      </Drawer>
      )}

      {/* Confirm Delete Branch Dialog */}
      {deletingTab && (
        <ConfirmDialog
          isOpen={Boolean(deletingTab)}
          onClose={() => setDeletingTab(null)}
          onConfirm={() => {
            if (deletingTab) {
              onDeleteBranch?.(deletingTab.rootId);
              setDeletingTab(null);
            }
          }}
          title="Delete Branch"
          description={`Are you sure you want to delete "${deletingTab.title}"? All messages in this branch will be permanently removed.`}
          confirmText="Delete"
          variant="destructive"
        />
      )}
    </>
  );
}
