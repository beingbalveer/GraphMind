import type { ConversationTree, TreeNode } from "@graphmind/shared";
import { buildLearningActionPrompt } from "@/components/chat/LearningActions";
import { nearestAssistantNode, selectedChatNode } from "./chatTargets";

export type PromptSuggestionKind = "quiz" | "summarize" | "flashcards" | "follow-up";

export interface PromptSuggestion {
  id: string;
  kind: PromptSuggestionKind;
  label: string;
  description: string;
  prompt?: string;
  parentNodeId?: string;
  nodeId?: string;
  highlightedText?: string;
}

export interface BuildPromptSuggestionsInput {
  tree: ConversationTree | null;
  isStreaming?: boolean;
  workspaceId?: string | null;
}

const MAX_SUGGESTIONS = 3;

function excerpt(text: string, limit = 80): string {
  const clean = text
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/(\*\*|__|~~)(.*?)\1/g, "$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  return clean.length > limit ? `${clean.slice(0, limit - 1)}…` : clean;
}

function siblingNodes(tree: ConversationTree, node: TreeNode): TreeNode[] {
  if (!node.parentId) return [];
  const parent = tree.nodes[node.parentId];
  if (!parent) return [];
  return parent.childrenIds
    .map((id) => tree.nodes[id])
    .filter(
      (candidate): candidate is TreeNode =>
        Boolean(candidate) &&
        candidate.id !== node.id &&
        candidate.content.trim().length > 0,
    );
}

/**
 * Derive 2–3 actionable prompt chips from the current conversation state.
 * Returns an empty list while streaming, before any assistant response exists,
 * or when the tree has no actionable node.
 */
export function buildPromptSuggestions({
  tree,
  isStreaming = false,
  workspaceId,
}: BuildPromptSuggestionsInput): PromptSuggestion[] {
  if (!tree || isStreaming) return [];
  const active = selectedChatNode(tree);
  const assistant = nearestAssistantNode(tree);
  if (!active || !assistant) return [];

  const quiz: PromptSuggestion = {
    id: "quiz",
    kind: "quiz",
    label: "Quiz me",
    description: "Run an active-recall check on the selected topic.",
    prompt: buildLearningActionPrompt("quiz"),
    parentNodeId: assistant.id,
    highlightedText: "Learning mode: quiz",
  };

  const summarize: PromptSuggestion = {
    id: "summarize-branch",
    kind: "summarize",
    label: "Summarize this branch",
    description: "Get a concise digest of the selected branch.",
    prompt:
      "Summarize this branch in 3 concise bullet points: state the main idea, how the key points connect, and what to remember.",
    parentNodeId: active.id,
    highlightedText: active.highlightedContext ?? "Summarize branch",
  };

  let followUp: PromptSuggestion | null = null;
  const siblings = siblingNodes(tree, active);
  if (siblings.length > 0) {
    const sibling = siblings[0];
    followUp = {
      id: "compare-branches",
      kind: "follow-up",
      label: "Compare branches",
      description: "Compare this branch with a sibling branch.",
      prompt: `Compare this branch with the alternative branch: "${excerpt(sibling.content)}". Explain the key differences and when each is more accurate.`,
      parentNodeId: active.id,
      highlightedText: "Compare branches",
    };
  } else if (active.highlightedContext?.trim()) {
    const concept = active.highlightedContext.trim();
    followUp = {
      id: "review-concept",
      kind: "follow-up",
      label: "Review this concept",
      description: `Revisit ${excerpt(concept, 40)} from a simpler angle.`,
      prompt: `Review the concept "${concept}" from this branch: state a simple useful model, then name one common misconception.`,
      parentNodeId: active.id,
      highlightedText: `Review ${excerpt(concept, 40)}`,
    };
  }

  const flashcards =
    workspaceId && assistant.content.trim().length > 0
      ? {
          id: "generate-flashcards",
          kind: "flashcards" as const,
          label: "Generate flashcards",
          description: "Create study cards from the selected assistant response.",
          nodeId: assistant.id,
        }
      : null;

  const suggestions: PromptSuggestion[] = [quiz];
  suggestions.push(followUp ?? summarize);
  if (flashcards) suggestions.push(flashcards);
  else if (followUp) suggestions.push(summarize);
  return suggestions.slice(0, MAX_SUGGESTIONS);
}
