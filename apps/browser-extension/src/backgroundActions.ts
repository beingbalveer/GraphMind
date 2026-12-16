import {
  GraphMindApiError,
  createNode,
  generateRoadmapFromPage,
  type FetchLike,
} from "./api";
import type { PageCapture } from "./capture";
import { loadSettings, saveSettings, type ExtensionSettings } from "./settings";

export const ADD_SELECTION_MENU_ID = "graphmind-add-selection";
export const ROADMAP_PAGE_MENU_ID = "graphmind-roadmap-page";

export interface CaptureMessage {
  type?: string;
  payload?: {
    selection?: string;
    url?: string;
    title?: string;
    capturedAt?: string;
  };
}

export interface CaptureResult {
  ok: boolean;
  node?: unknown;
  job?: unknown;
  error?: string;
}

export interface ContextMenuClickInfo {
  menuItemId: string;
  selectionText?: string;
}

export interface ContextMenuTab {
  id?: number;
  url?: string;
  title?: string;
}

export interface RawCapture {
  selection?: string;
  url?: string;
  title?: string;
  capturedAt?: string;
}

export type RequestPageCapture = (tabId: number | undefined) => Promise<PageCapture | null>;

export interface ContextMenuHandlerDeps {
  requestCapture?: RequestPageCapture;
  loadSettings?: () => Promise<ExtensionSettings>;
  addCapture?: (
    settings: ExtensionSettings,
    capture: RawCapture & { url: string },
  ) => Promise<CaptureResult>;
  generateRoadmap?: (
    settings: ExtensionSettings,
    capture: RawCapture & { url: string },
  ) => Promise<CaptureResult>;
  setBadge?: (tabId: number | undefined, ok: boolean) => Promise<void> | void;
}

export function errorMessage(error: unknown): string {
  if (error instanceof GraphMindApiError || error instanceof Error) {
    return error.message;
  }
  return "Unexpected GraphMind extension error.";
}

export async function addCaptureToGraphMind(
  settings: ExtensionSettings,
  capture: RawCapture & { url?: string },
  fetchImpl?: FetchLike,
): Promise<CaptureResult> {
  if (!capture.url) {
    return { ok: false, error: "No page URL is available." };
  }
  const url = capture.url;
  try {
    const node = await createNode(settings, { ...capture, url }, fetchImpl);
    if (!settings.workspaceId && node.workspaceId) {
      await saveSettings({ ...settings, workspaceId: node.workspaceId });
    }
    return { ok: true, node };
  } catch (error) {
    return { ok: false, error: errorMessage(error) };
  }
}

export async function generateRoadmapFromCapture(
  settings: ExtensionSettings,
  capture: RawCapture & { url?: string },
  fetchImpl?: FetchLike,
): Promise<CaptureResult> {
  if (!capture.url) {
    return { ok: false, error: "No page URL is available." };
  }
  const url = capture.url;
  try {
    const job = await generateRoadmapFromPage(settings, { ...capture, url }, { fetchImpl });
    return { ok: true, job };
  } catch (error) {
    return { ok: false, error: errorMessage(error) };
  }
}

export async function handleBackgroundMessage(message: CaptureMessage): Promise<CaptureResult> {
  if (!message?.type || !message.payload) {
    return { ok: false, error: "Unsupported GraphMind message." };
  }
  const settings = await loadSettings();
  if (message.type === "CAPTURE_SELECTION") {
    return addCaptureToGraphMind(settings, message.payload);
  }
  if (message.type === "GENERATE_ROADMAP_FROM_PAGE") {
    return generateRoadmapFromCapture(settings, message.payload);
  }
  return { ok: false, error: "Unsupported GraphMind message." };
}

function isPageCapture(value: unknown): value is PageCapture {
  if (!value || typeof value !== "object") return false;
  const capture = value as Record<string, unknown>;
  return typeof capture.url === "string" && capture.url.trim().length > 0;
}

export function extractPageCaptureResponse(response: unknown): PageCapture | null {
  if (!response || typeof response !== "object") return null;
  const data = response as { ok?: unknown; capture?: unknown; error?: string };
  if (data.ok !== true || !isPageCapture(data.capture)) return null;
  const capture = data.capture;
  return {
    selection: typeof capture.selection === "string" ? capture.selection : "",
    url: capture.url,
    title: typeof capture.title === "string" ? capture.title : "",
    capturedAt:
      typeof capture.capturedAt === "string" ? capture.capturedAt : new Date().toISOString(),
  };
}

export function requestTabPageCapture(tabId: number | undefined): Promise<PageCapture | null> {
  if (typeof tabId !== "number") return Promise.resolve(null);
  if (typeof chrome === "undefined" || !chrome.tabs?.sendMessage) {
    return Promise.resolve(null);
  }
  try {
    return chrome.tabs
      .sendMessage(tabId, { type: "GET_PAGE_CAPTURE" })
      .then((response) => extractPageCaptureResponse(response))
      .catch(() => null);
  } catch {
    return Promise.resolve(null);
  }
}

/**
 * Resolve page URL, title, and selection for a context-menu action. Chrome
 * redacts `tab.url`/`tab.title` without the `tabs` permission, so prefer the
 * content script's `GET_PAGE_CAPTURE` response and fall back to the tab and
 * the context-menu selection text only when the content script is unavailable.
 */
export async function resolveContextMenuCapture(
  info: ContextMenuClickInfo,
  tab: ContextMenuTab,
  requestCapture: RequestPageCapture = requestTabPageCapture,
): Promise<RawCapture | null> {
  let fromContent: PageCapture | null = null;
  try {
    fromContent = await requestCapture(tab.id);
  } catch {
    fromContent = null;
  }
  const url = (fromContent?.url ?? "").trim() || (tab.url ?? "").trim();
  if (!url) return null;
  const title = (fromContent?.title ?? "").trim() || (tab.title ?? "").trim();
  const selectionText = (info.selectionText ?? "").trim();
  if (info.menuItemId === ADD_SELECTION_MENU_ID) {
    return {
      url,
      title,
      selection: selectionText || (fromContent?.selection ?? "").trim(),
    };
  }
  return {
    url,
    title,
    selection: (fromContent?.selection ?? "").trim() || selectionText,
    capturedAt: fromContent?.capturedAt,
  };
}

export async function handleContextMenuClick(
  info: ContextMenuClickInfo,
  tab: ContextMenuTab,
  deps: ContextMenuHandlerDeps = {},
): Promise<CaptureResult> {
  const requestCapture = deps.requestCapture ?? requestTabPageCapture;
  const capture = await resolveContextMenuCapture(info, tab, requestCapture);
  let result: CaptureResult;
  if (!capture) {
    result = { ok: false, error: "No page URL is available." };
  } else {
    try {
      const settings = await (deps.loadSettings ?? loadSettings)();
      const rawCapture = { ...capture, url: capture.url as string };
      result =
        info.menuItemId === ROADMAP_PAGE_MENU_ID
          ? await (deps.generateRoadmap ?? generateRoadmapFromCapture)(settings, rawCapture)
          : await (deps.addCapture ?? addCaptureToGraphMind)(settings, rawCapture);
    } catch (error) {
      result = { ok: false, error: errorMessage(error) };
    }
  }
  if (deps.setBadge) {
    try {
      await deps.setBadge(tab.id, result.ok);
    } catch {
      // Badge feedback is best-effort; the persisted result remains in GraphMind.
    }
  }
  return result;
}
