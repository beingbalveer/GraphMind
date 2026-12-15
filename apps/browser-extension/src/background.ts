import { GraphMindApiError, createNode, generateRoadmapFromPage } from "./api";
import { loadSettings, saveSettings, type ExtensionSettings } from "./settings";

interface CaptureMessage {
  type?: string;
  payload?: {
    selection?: string;
    url?: string;
    title?: string;
    capturedAt?: string;
  };
}

interface CaptureResult {
  ok: boolean;
  node?: unknown;
  job?: unknown;
  error?: string;
}

function errorMessage(error: unknown): string {
  if (error instanceof GraphMindApiError || error instanceof Error) {
    return error.message;
  }
  return "Unexpected GraphMind extension error.";
}

async function addCaptureToGraphMind(
  settings: ExtensionSettings,
  capture: { selection?: string; url?: string; title?: string; capturedAt?: string },
): Promise<CaptureResult> {
  if (!capture.url) {
    return { ok: false, error: "No page URL is available." };
  }
  const url = capture.url;
  try {
    const node = await createNode(settings, { ...capture, url });
    if (!settings.workspaceId && node.workspaceId) {
      await saveSettings({ ...settings, workspaceId: node.workspaceId });
    }
    return { ok: true, node };
  } catch (error) {
    return { ok: false, error: errorMessage(error) };
  }
}

async function generateRoadmap(
  settings: ExtensionSettings,
  capture: { selection?: string; url?: string; title?: string; capturedAt?: string },
): Promise<CaptureResult> {
  if (!capture.url) {
    return { ok: false, error: "No page URL is available." };
  }
  const url = capture.url;
  try {
    const job = await generateRoadmapFromPage(settings, { ...capture, url });
    return { ok: true, job };
  } catch (error) {
    return { ok: false, error: errorMessage(error) };
  }
}

async function handleMessage(message: CaptureMessage): Promise<CaptureResult> {
  if (!message?.type || !message.payload) {
    return { ok: false, error: "Unsupported GraphMind message." };
  }
  const settings = await loadSettings();
  if (message.type === "CAPTURE_SELECTION") {
    return addCaptureToGraphMind(settings, message.payload);
  }
  if (message.type === "GENERATE_ROADMAP_FROM_PAGE") {
    return generateRoadmap(settings, message.payload);
  }
  return { ok: false, error: "Unsupported GraphMind message." };
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  void handleMessage(message as CaptureMessage)
    .then(sendResponse)
    .catch((error) =>
      sendResponse({ ok: false, error: errorMessage(error) } satisfies CaptureResult),
    );
  return true;
});

async function flashBadge(tabId: number | undefined, text: string, color: string): Promise<void> {
  try {
    await chrome.action.setBadgeBackgroundColor({ color, tabId });
    await chrome.action.setBadgeText({ text, tabId });
    if (text) {
      setTimeout(() => {
        void chrome.action.setBadgeText({ text: "", tabId }).catch(() => undefined);
      }, 2500);
    }
  } catch {
    // Badge feedback is best-effort; the persisted result remains in GraphMind.
  }
}

chrome.runtime.onInstalled.addListener(() => {
  void chrome.contextMenus
    .removeAll()
    .catch(() => undefined)
    .then(() => {
      chrome.contextMenus.create({
        id: "graphmind-add-selection",
        title: "Add selection to GraphMind",
        contexts: ["selection"],
      });
      chrome.contextMenus.create({
        id: "graphmind-roadmap-page",
        title: "Generate roadmap from this page",
        contexts: ["page", "selection"],
      });
    });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  void (async () => {
    const settings = await loadSettings();
    const capture = {
      selection: info.selectionText ?? "",
      url: tab.url ?? "",
      title: tab.title ?? "",
    };
    const result =
      info.menuItemId === "graphmind-add-selection"
        ? await addCaptureToGraphMind(settings, capture)
        : await generateRoadmap(settings, capture);
    await flashBadge(tab.id, result.ok ? "✓" : "!", result.ok ? "#16a34a" : "#dc2626");
  })();
});
