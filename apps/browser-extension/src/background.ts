import {
  ADD_SELECTION_MENU_ID,
  ROADMAP_PAGE_MENU_ID,
  errorMessage,
  handleBackgroundMessage,
  handleContextMenuClick,
  type CaptureMessage,
  type CaptureResult,
} from "./backgroundActions";

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  void handleBackgroundMessage(message as CaptureMessage)
    .then(sendResponse)
    .catch((error) =>
      sendResponse({ ok: false, error: errorMessage(error) } satisfies CaptureResult),
    );
  return true;
});

async function flashBadge(tabId: number | undefined, ok: boolean): Promise<void> {
  try {
    await chrome.action.setBadgeBackgroundColor({
      color: ok ? "#16a34a" : "#dc2626",
      tabId,
    });
    await chrome.action.setBadgeText({ text: ok ? "✓" : "!", tabId });
    setTimeout(() => {
      void chrome.action.setBadgeText({ text: "", tabId }).catch(() => undefined);
    }, 2500);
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
        id: ADD_SELECTION_MENU_ID,
        title: "Add selection to GraphMind",
        contexts: ["selection"],
      });
      chrome.contextMenus.create({
        id: ROADMAP_PAGE_MENU_ID,
        title: "Generate roadmap from this page",
        contexts: ["page", "selection"],
      });
    });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  void handleContextMenuClick(info, tab, { setBadge: flashBadge });
});
