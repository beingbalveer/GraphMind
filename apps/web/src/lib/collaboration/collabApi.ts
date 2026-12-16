import { apiFetch } from "@/lib/apiClient";
import type { CollaborationOp, CollaborationState } from "./crdt";

export type CollaborationKind = "conversation" | "curriculum";

export interface CollaborationCursor {
  x: number;
  y: number;
}

export interface CollaborationPeer {
  connectionId: string;
  userId: string;
  displayName: string;
  role: "owner" | "editor" | "viewer" | string;
  cursor?: CollaborationCursor | null;
  typing?: boolean;
  focusNodeId?: string | null;
}

export interface CollaborationSnapshot {
  workspaceId: string;
  chatId: string;
  kind: CollaborationKind;
  revision: number;
  state: CollaborationState;
  ops: CollaborationOp[];
  peers: CollaborationPeer[];
  peerCount: number;
  role: string;
}

export function isCollaborationEnabled(): boolean {
  return process.env.NEXT_PUBLIC_COLLABORATION_ENABLED === "true";
}

export function collaborationEndpoint(
  workspaceId: string,
  chatId: string,
  kind: CollaborationKind,
): string {
  return `/workspaces/${encodeURIComponent(workspaceId)}/chats/${encodeURIComponent(chatId)}/collaboration?kind=${kind}`;
}

export function fetchCollaborationSnapshot(
  workspaceId: string,
  chatId: string,
  kind: CollaborationKind = "conversation",
): Promise<CollaborationSnapshot> {
  return apiFetch<CollaborationSnapshot>(collaborationEndpoint(workspaceId, chatId, kind));
}

export function collaborationWebSocketUrl(
  workspaceId: string,
  chatId: string,
  kind: CollaborationKind = "conversation",
): string {
  const base = process.env.NEXT_PUBLIC_API_URL || "";
  let origin = "";
  if (base) {
    origin = base.replace(/^http:/i, "ws:").replace(/^https:/i, "wss:").replace(/\/+$/, "");
  } else if (typeof window !== "undefined") {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    origin = `${protocol}//${window.location.host}`;
  } else {
    origin = "ws://localhost";
  }
  return `${origin}/api/v1/workspaces/${encodeURIComponent(workspaceId)}/chats/${encodeURIComponent(chatId)}/collaboration/ws?kind=${kind}`;
}
