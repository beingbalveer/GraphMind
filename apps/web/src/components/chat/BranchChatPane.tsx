"use client";

import React, { useState, useRef, useEffect, useMemo, useCallback } from "react";
import {
  X,
  GitBranch,
  CornerDownLeft,
  Loader2,
  Plus,
  Code2,
  Scale,
  AlertTriangle,
  Lightbulb,
  MoreVertical,
  Pin,
  PinOff,
  Pencil,
  Trash2,
} from "lucide-react";
import {
  ConversationTree,
  TreeNode,
  getAncestorPath,
  getSiblingSubBranches,
  getBranchLinearLeafNode,
} from "@graphmind/shared";

import { Button } from "@/components/ui/button";
import { DropdownMenu } from "@/components/ui/dropdown-menu";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ChatMessage } from "./ChatMessage";

export interface SiblingTab {
  id: string;
  rootId: string;
  leafId: string;
  title: string;
  prompt: string;
  pinned?: boolean;
}

interface BranchChatPaneProps {
  tree: ConversationTree | null;
  branchLeafNodeId: string;
  highlightedContext?: string;
  isStreaming?: boolean;
  streamingNodeId?: string | null;
  onClose: () => void;
  onSelectBranchLeaf: (leafId: string) => void;
  onSendBranchMessage: (prompt: string, parentNodeId: string) => void;
  onSendNewSiblingBranch: (prompt: string, parentNodeId: string, highlightedContext: string) => void;
  onDeleteBranch?: (rootNodeId: string) => void;
  onRenameBranch?: (rootNodeId: string, newTitle: string) => void;
  onTogglePinBranch?: (rootNodeId: string, pinned: boolean) => void;
  onRegenerate?: (nodeId: string) => void;
  onEditUserMessage?: (userNodeId: string, newContent: string) => void;
  onSwitchBranch?: (nodeId: string) => void;
  onExploreBranch?: (parentNodeId: string, highlightedText: string) => void;
  onOpenSideBranch?: (childNodeId: string, excerpt: string) => void;
  onRateResponse?: (nodeId: string, rating: "up" | "down" | null) => void;
}

export function BranchChatPane({
  tree,
  branchLeafNodeId,
  highlightedContext,
  isStreaming = false,
  streamingNodeId = null,
  onClose,
  onSelectBranchLeaf,
  onSendBranchMessage,
  onSendNewSiblingBranch,
  onDeleteBranch,
  onRenameBranch,
  onTogglePinBranch,
  onRegenerate,
  onEditUserMessage,
  onSwitchBranch,
  onExploreBranch,
  onOpenSideBranch,
  onRateResponse,
}: BranchChatPaneProps) {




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
  const prevBranchLeafIdRef = useRef<string | null>(null);
  const prevDraftingRef = useRef<boolean>(isDraftingNewTab);
  const scrollPositionsRef = useRef<Record<string, number>>({});

  // Compute full lineage for the currently active leaf node
  const activeLineage: TreeNode[] = useMemo(() => {
    if (!tree || !branchLeafNodeId || !tree.nodes[branchLeafNodeId]) return [];
    return getAncestorPath(tree, branchLeafNodeId);
  }, [tree, branchLeafNodeId]);

  // Find the active sub-branch root node (the last node containing highlighted context)
  const branchRootIndex = useMemo(() => {

    for (let i = activeLineage.length - 1; i >= 0; i--) {
      if (activeLineage[i].highlightedContext) return i;
    }
    return 0;
  }, [activeLineage]);

  const activeBranchRoot = activeLineage[branchRootIndex];
  const parentNodeId =
    activeBranchRoot?.parentId ||
    (branchRootIndex > 0 ? activeLineage[branchRootIndex - 1].id : null);


  const displayContext =
    highlightedContext ||
    activeBranchRoot?.highlightedContext ||
    (activeBranchRoot ? activeBranchRoot.content.slice(0, 45) : "Topic");

  // Discover all sibling sub-branches stemming from the same parent context
  const siblingTabs: SiblingTab[] = useMemo(() => {
    if (!tree || !parentNodeId) {
      const isPinned = Boolean(activeBranchRoot?.metadata?.pinned);
      const customTitle = activeBranchRoot?.metadata?.title as string | undefined;
      return [
        {
          id: branchLeafNodeId,
          rootId: activeBranchRoot?.id || branchLeafNodeId,
          leafId: branchLeafNodeId,
          title: customTitle || "Branch 1",
          prompt: activeBranchRoot?.content || "Branch 1",
          pinned: isPinned,
        },
      ];
    }

    const siblingRoots = getSiblingSubBranches(tree, parentNodeId, displayContext);
    if (siblingRoots.length === 0) {
      const isPinned = Boolean(activeBranchRoot?.metadata?.pinned);
      const customTitle = activeBranchRoot?.metadata?.title as string | undefined;
      return [
        {
          id: branchLeafNodeId,
          rootId: activeBranchRoot?.id || branchLeafNodeId,
          leafId: branchLeafNodeId,
          title: customTitle || "Branch 1",
          prompt: activeBranchRoot?.content || "Branch 1",
          pinned: isPinned,
        },
      ];
    }

    const tabs = siblingRoots.map((root, idx) => {
      const leaf = getBranchLinearLeafNode(tree, root.id);


      // Clean semantic title from user prompt or saved metadata
      let title = (root.metadata?.title as string | undefined) || "";
      if (!title) {
        title = `Tab ${idx + 1}`;
        const content = root.content.trim().toLowerCase();
        if (content.startsWith("explain")) {
          title = "Explain";
        } else if (content.includes("code") || content.includes("example")) {
          title = "Code";
        } else if (content.includes("pros") || content.includes("tradeoff") || content.includes("compare")) {
          title = "Tradeoffs";
        } else if (content.includes("pitfall") || content.includes("edge case") || content.includes("mistake")) {
          title = "Pitfalls";
        } else if (root.content.trim().length > 0) {
          const raw = root.content.trim();
          title = raw.length > 16 ? raw.slice(0, 14) + "…" : raw;
        }
      }

      const pinned = Boolean(root.metadata?.pinned);

      return {
        id: root.id,
        rootId: root.id,
        leafId: leaf.id,
        title,
        prompt: root.content,
        pinned,
      };
    });

    // Sort pinned tabs first
    return tabs.sort((a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0));
  }, [tree, parentNodeId, displayContext, branchLeafNodeId, activeBranchRoot]);


  // Active branch messages
  const branchMessages: TreeNode[] = useMemo(() => {
    if (isDraftingNewTab) return [];
    if (branchRootIndex === -1 || activeLineage.length === 0) return activeLineage;
    return activeLineage.slice(branchRootIndex);
  }, [activeLineage, branchRootIndex, isDraftingNewTab]);

  // Track scroll position per tab
  const handleScroll = useCallback(() => {
    if (!scrollRef.current) return;
    const currentKey = isDraftingNewTab ? "__draft__" : branchLeafNodeId;
    if (currentKey) {
      scrollPositionsRef.current[currentKey] = scrollRef.current.scrollTop;
    }
  }, [isDraftingNewTab, branchLeafNodeId]);

  // Scroll position restoration on tab switch or follow during streaming
  useEffect(() => {
    const currentKey = isDraftingNewTab ? "__draft__" : branchLeafNodeId;
    const wasDrafting = prevDraftingRef.current;
    const isNewBranch = prevBranchLeafIdRef.current !== branchLeafNodeId;
    const isTabSwitch = isNewBranch || wasDrafting !== isDraftingNewTab;

    prevBranchLeafIdRef.current = branchLeafNodeId;
    prevDraftingRef.current = isDraftingNewTab;

    if (!scrollRef.current) return;

    if (isTabSwitch) {
      // Restore previously saved scroll position for this specific tab
      if (currentKey && typeof scrollPositionsRef.current[currentKey] === "number") {
        scrollRef.current.scrollTop = scrollPositionsRef.current[currentKey];
      } else {
        // Default to bottom for a new branch view, or top for draft view
        scrollRef.current.scrollTop = isDraftingNewTab ? 0 : scrollRef.current.scrollHeight;
      }
    } else if (isStreaming && bottomRef.current) {
      bottomRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [branchMessages, isStreaming, branchLeafNodeId, isDraftingNewTab]);

  // Focus input when opening draft tab
  useEffect(() => {
    if (isDraftingNewTab) {
      inputRef.current?.focus();
    }
  }, [isDraftingNewTab]);

  // Auto-focus rename input when it appears
  useEffect(() => {
    if (renamingTabId) {
      setTimeout(() => renameInputRef.current?.focus(), 0);
    }
  }, [renamingTabId]);

  const startRename = useCallback((tab: SiblingTab) => {
    setRenamingTabId(tab.id);
    setRenameValue(tab.title || "");
  }, []);

  const commitRename = useCallback(() => {
    if (!renamingTabId || !renameValue.trim()) {
      setRenamingTabId(null);
      return;
    }
    onRenameBranch?.(renamingTabId, renameValue.trim());
    setRenamingTabId(null);
  }, [renamingTabId, renameValue, onRenameBranch]);

  const handleSelectTab = useCallback(
    (leafId: string) => {
      // Save scroll state before switching
      if (scrollRef.current) {
        const currentKey = isDraftingNewTab ? "__draft__" : branchLeafNodeId;
        if (currentKey) {
          scrollPositionsRef.current[currentKey] = scrollRef.current.scrollTop;
        }
      }
      setIsDraftingNewTab(false);
      onSelectBranchLeaf(leafId);
    },
    [isDraftingNewTab, branchLeafNodeId, onSelectBranchLeaf]
  );

  const handleStartNewTab = useCallback(() => {
    // Save scroll state before opening draft
    if (scrollRef.current) {
      const currentKey = isDraftingNewTab ? "__draft__" : branchLeafNodeId;
      if (currentKey) {
        scrollPositionsRef.current[currentKey] = scrollRef.current.scrollTop;
      }
    }
    setIsDraftingNewTab(true);
    setInputPrompt("");
  }, [isDraftingNewTab, branchLeafNodeId]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!inputPrompt.trim() || isStreaming) return;

    if (isDraftingNewTab) {
      if (parentNodeId) {
        onSendNewSiblingBranch(inputPrompt.trim(), parentNodeId, displayContext);
        setIsDraftingNewTab(false);
      }
    } else {
      onSendBranchMessage(inputPrompt.trim(), branchLeafNodeId);
    }
    setInputPrompt("");
  };

  const handleQuickPrompt = (template: string) => {
    if (!parentNodeId || isStreaming) return;
    const prompt = template.replace("{topic}", displayContext);
    onSendNewSiblingBranch(prompt, parentNodeId, displayContext);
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

  return (
    <div className="w-full h-full flex flex-col bg-background font-sans select-text">
      {/* Tabbed Header with Sibling Sub-Branches */}
      <div className="h-13 px-3 sm:px-5 border-b border-border flex items-end justify-between shrink-0 bg-background z-10">
        <div className="flex items-end space-x-2 min-w-0 pr-2 overflow-x-auto no-scrollbar">
          {/* Main Excerpt Identifier Badge */}
          <div className="flex items-center space-x-1.5 px-2.5 py-1 rounded-md bg-surface text-foreground text-xs font-medium shrink-0 mb-2 mr-2 border border-border-subtle">
            <GitBranch className="w-3.5 h-3.5 text-foreground-muted shrink-0" />
            <span className="max-w-[130px] truncate text-xs">{displayContext}</span>
          </div>

          {/* Sibling Sub-Branch Tabs */}
          {siblingTabs.map((tab) => {
            const isActive = !isDraftingNewTab && tab.leafId === branchLeafNodeId;
            const isRenaming = renamingTabId === tab.id;

            return (
              <div
                key={tab.id}
                onClick={() => !isRenaming && handleSelectTab(tab.leafId)}
                className={`group relative flex items-center space-x-1.5 px-3 pb-2 pt-1.5 text-xs font-medium transition-colors cursor-pointer select-none shrink-0 border-b-2 -mb-px ${
                  isActive
                    ? "border-foreground text-foreground font-semibold"
                    : "border-transparent text-foreground-muted hover:text-foreground hover:border-border"
                }`}
                title={tab.prompt || tab.title}
              >
                {tab.pinned && (
                  <Pin className="w-3 h-3 text-foreground-muted shrink-0 fill-foreground-muted/30" />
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
                    className="bg-surface border border-border-strong rounded px-1.5 py-0.5 text-xs text-foreground outline-none ring-1 ring-border-strong max-w-[110px]"
                  />
                ) : (
                  <span className="truncate max-w-[120px] leading-snug">{tab.title}</span>
                )}

                {/* 3-dot context menu for branch tab */}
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
                          aria-label="Branch tab options"
                          className="shrink-0 text-foreground-muted hover:text-foreground"
                        >
                          <MoreVertical className="w-3.5 h-3.5" />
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
              </div>
            );
          })}

          {/* Plus Button: Add New Sibling Sub-Branch Tab */}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={handleStartNewTab}
            className={`flex items-center justify-center h-auto px-2 pb-2.5 pt-1 text-xs font-medium transition-colors cursor-pointer select-none shrink-0 border-b-2 rounded-none -mb-px shadow-none ${
              isDraftingNewTab
                ? "border-foreground text-foreground font-semibold bg-transparent"
                : "border-transparent text-foreground-muted hover:text-foreground hover:border-border bg-transparent"
            }`}
            title="Create new sub-branch query on this topic"
            aria-label="Create new sub-branch query on this topic"
          >
            <Plus className="w-4 h-4" />
          </Button>
        </div>

        {/* Close Side Branch View */}
        <div className="mb-2">
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={onClose}
            className="h-8 w-8 text-foreground-muted hover:text-foreground shrink-0 cursor-pointer"
            title="Close branch view"
            aria-label="Close branch view"
          >
            <X className="w-4 h-4" />
          </Button>
        </div>
      </div>

      {/* Messages Scroll Area or New Tab Starter View */}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4 text-sm bg-background"
      >
        {isDraftingNewTab ? (
          /* Blank Draft Tab Starter View - Coursera 2-Column Card Style */
          <div className="flex-1 flex flex-col justify-center max-w-xl mx-auto py-8 space-y-5 animate-in fade-in duration-150">
            <div className="rounded-2xl border border-border bg-surface p-5 shadow-2xs space-y-4">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <h3 className="text-sm font-semibold text-foreground">
                  Explorations for &ldquo;{displayContext}&rdquo;
                </h3>
                <span className="text-2xs text-foreground-muted font-medium">Quick Starters</span>
              </div>

              {/* 2-Column Template Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {starterTemplates.map((tpl, i) => {
                  const Icon = tpl.icon;
                  return (
                    <Button
                      key={i}
                      type="button"
                      variant="outline"
                      onClick={() => handleQuickPrompt(tpl.prompt)}
                      disabled={isStreaming}
                      className="p-3 h-auto rounded-xl border border-border hover:border-border-strong hover:bg-surface-hover text-left transition-all group flex items-start space-x-2.5 cursor-pointer justify-start"
                    >
                      <div className="p-1.5 rounded-lg bg-surface-hover text-foreground-muted group-hover:text-foreground shrink-0 transition-colors">
                        <Icon className="w-3.5 h-3.5" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-foreground group-hover:text-foreground">
                          {tpl.title}
                        </div>
                        <p className="text-2xs text-foreground-muted leading-snug mt-0.5 whitespace-normal">
                          {tpl.desc}
                        </p>
                      </div>
                    </Button>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          /* Active Branch Conversation Messages - Rendered using single global ChatMessage component */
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
                    onOpenSideBranch={onOpenSideBranch}
                    onRateResponse={onRateResponse}
                  />
                );
              });
            })()}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Dedicated Branch Input Bar */}
      <div className="p-3 sm:p-4 border-t border-border bg-background shrink-0">
        <form onSubmit={handleSubmit} className="relative flex items-center">
          <input
            ref={inputRef}
            type="text"
            aria-label={
              isDraftingNewTab
                ? "Ask a new sub-branch question"
                : "Ask follow-up in this tab"
            }
            value={inputPrompt}
            onChange={(e) => setInputPrompt(e.target.value)}
            placeholder={
              isDraftingNewTab
                ? `Ask anything about "${displayContext}"...`
                : "Ask follow-up in this tab..."
            }
            disabled={isStreaming}
            className="w-full pl-3.5 pr-10 py-2.5 rounded-xl border border-border bg-surface text-xs sm:text-sm text-foreground placeholder:text-foreground-muted focus:outline-none focus:ring-1 focus:ring-border-strong shadow-2xs disabled:opacity-50 transition-all"
          />
          <Button
            type="submit"
            variant="secondary"
            size="icon-sm"
            disabled={!inputPrompt.trim() || isStreaming}
            className="absolute right-1.5 h-7 w-7 rounded-lg border border-border disabled:opacity-30 disabled:cursor-not-allowed transition-all"
            title={isDraftingNewTab ? "Start new sub-branch tab" : "Send follow-up"}
            aria-label={isDraftingNewTab ? "Start new sub-branch tab" : "Send follow-up"}
          >
            {isStreaming ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin text-foreground-muted" />
            ) : (
              <CornerDownLeft className="w-3.5 h-3.5 text-foreground" />
            )}
          </Button>
        </form>
      </div>

      {/* Delete Branch Confirmation Dialog */}
      <ConfirmDialog
        isOpen={Boolean(deletingTab)}
        onClose={() => setDeletingTab(null)}
        onConfirm={() => {
          if (deletingTab) {
            onDeleteBranch?.(deletingTab.rootId);
            const remaining = siblingTabs.filter((t) => t.id !== deletingTab.id);
            if (remaining.length > 0) {
              onSelectBranchLeaf(remaining[0].leafId);
            } else {
              onClose();
            }
            setDeletingTab(null);
          }
        }}
        title="Delete branch"
        description="Are you sure you want to delete this branch and all its responses? This action cannot be undone."
        confirmText="Delete"
        variant="destructive"
      />
    </div>
  );
}

