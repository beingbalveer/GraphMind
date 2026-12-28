import {
  GraphMindApiError,
  createNode,
  generateRoadmapFromPage,
  listWorkspaces,
  workspaceWebUrl,
} from "./api";
import { buildPagePayload, normalizeSelection, type PageCapture } from "./capture";
import { hasGraphMindSession } from "./session";
import {
  loadSettings,
  normalizeBaseUrl,
  saveSettings,
  type ExtensionSettings,
} from "./settings";

function byId<T extends HTMLElement>(id: string): T {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing popup element #${id}`);
  return element as T;
}

const authStatus = byId<HTMLParagraphElement>("auth-status");
const workspaceSelect = byId<HTMLSelectElement>("workspace-select");
const pageTitle = byId<HTMLParagraphElement>("page-title");
const pageUrl = byId<HTMLParagraphElement>("page-url");
const selectionPreview = byId<HTMLParagraphElement>("selection-preview");
const addButton = byId<HTMLButtonElement>("add-selection");
const roadmapButton = byId<HTMLButtonElement>("generate-roadmap");
const statusEl = byId<HTMLParagraphElement>("status");
const workspaceLink = byId<HTMLAnchorElement>("workspace-link");
const openOptionsButton = byId<HTMLButtonElement>("open-options");

let settings: ExtensionSettings;
let capture: PageCapture | null = null;
let busy = false;

function setStatus(message: string, tone: "neutral" | "success" | "error" = "neutral"): void {
  statusEl.textContent = message;
  statusEl.dataset.tone = tone === "neutral" ? "" : tone;
}

function refreshButtons(): void {
  const hasWorkspace = Boolean(workspaceSelect.value);
  const hasSelection = Boolean(capture?.selection);
  const canUsePage = Boolean(capture?.url);
  addButton.disabled = busy || !hasSelection || !hasWorkspace;
  roadmapButton.disabled = busy || !canUsePage;
}

async function refreshAuthStatus(): Promise<void> {
  if (settings.token) {
    authStatus.textContent = "Using the saved API token.";
    return;
  }
  const hasCookie = await hasGraphMindSession(settings.apiBaseUrl, {
    get: (details) => chrome.cookies.get(details),
  });
  authStatus.textContent = hasCookie
    ? "Signed in with your GraphMind browser session."
    : "Not signed in. Sign in to GraphMind or add an API token in Settings.";
}

async function populateWorkspaces(): Promise<void> {
  workspaceSelect.disabled = true;
  workspaceSelect.replaceChildren(new Option("Loading workspaces…", ""));
  try {
    const workspaces = await listWorkspaces(settings);
    workspaceSelect.replaceChildren();
    if (workspaces.length === 0) {
      workspaceSelect.append(new Option("No workspaces found", ""));
      setStatus("Create a workspace in GraphMind first.", "error");
      return;
    }
    for (const workspace of workspaces) {
      workspaceSelect.append(new Option(workspace.name, workspace.id));
    }
    const preferred = workspaces.find((item) => item.id === settings.workspaceId);
    const selected = preferred ?? workspaces[0];
    workspaceSelect.value = selected.id;
    if (selected.id !== settings.workspaceId) {
      settings = await saveSettings({ ...settings, workspaceId: selected.id });
    }
  } catch (error) {
    workspaceSelect.replaceChildren(new Option("Could not load workspaces", ""));
    setStatus(
      error instanceof GraphMindApiError
        ? error.message
        : "Could not load GraphMind workspaces.",
      "error",
    );
  } finally {
    workspaceSelect.disabled = false;
    refreshButtons();
  }
}

async function loadCurrentPage(): Promise<void> {
  try {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    const tab = tabs[0];
    if (!tab) {
      pageTitle.textContent = "No active tab";
      return;
    }
    let result: { ok?: boolean; capture?: PageCapture; error?: string } | undefined;
    if (typeof tab.id === "number") {
      try {
        result = (await chrome.tabs.sendMessage(tab.id, {
          type: "GET_PAGE_CAPTURE",
        })) as typeof result;
      } catch {
        result = undefined;
      }
    }
    if (result?.ok && result.capture) {
      capture = result.capture;
    } else if (tab.url) {
      try {
        capture = buildPagePayload({
          selection: "",
          url: tab.url,
          title: tab.title ?? "",
        });
      } catch {
        capture = null;
      }
    }
    if (!capture) {
      pageTitle.textContent = "This page cannot be captured";
      pageUrl.textContent = "";
      selectionPreview.textContent = "Open an http(s) page or highlight text to capture.";
      refreshButtons();
      return;
    }
    pageTitle.textContent = capture.title;
    pageUrl.textContent = capture.url;
    selectionPreview.textContent = capture.selection
      ? `Selected: ${capture.selection}`
      : "No text selected. Highlight text to add it as a node.";
    refreshButtons();
  } catch (error) {
    pageTitle.textContent = "Could not inspect the active tab";
    selectionPreview.textContent =
      error instanceof Error ? error.message : "Try reopening the popup.";
  }
}

function currentSettings(): ExtensionSettings {
  return { ...settings, workspaceId: workspaceSelect.value };
}

addButton.addEventListener("click", async () => {
  if (!capture || busy) return;
  busy = true;
  refreshButtons();
  setStatus("Adding to GraphMind…");
  try {
    const node = await createNode(
      currentSettings(),
      capture,
      undefined,
      { workspaceId: workspaceSelect.value },
    );
    setStatus(`Added to ${node.workspaceId}. Node ${node.id}.`, "success");
    workspaceLink.hidden = false;
    workspaceLink.href = workspaceWebUrl(settings, node.workspaceId);
  } catch (error) {
    setStatus(
      error instanceof GraphMindApiError ? error.message : "Could not add to GraphMind.",
      "error",
    );
  } finally {
    busy = false;
    refreshButtons();
  }
});

roadmapButton.addEventListener("click", async () => {
  if (!capture || busy) return;
  busy = true;
  refreshButtons();
  setStatus("Submitting roadmap request…");
  try {
    const job = await generateRoadmapFromPage(settings, {
      ...capture,
      selection: normalizeSelection(capture.selection),
    });
    setStatus(
      `Roadmap generation queued (job ${job.id}). Open GraphMind to follow its progress.`,
      "success",
    );
  } catch (error) {
    setStatus(
      error instanceof GraphMindApiError
        ? error.message
        : "Could not generate a roadmap from this page.",
      "error",
    );
  } finally {
    busy = false;
    refreshButtons();
  }
});

workspaceSelect.addEventListener("change", () => {
  void (async () => {
    try {
      settings = await saveSettings({ ...settings, workspaceId: workspaceSelect.value });
    } catch (error) {
      setStatus(
        error instanceof Error ? error.message : "Could not save the active workspace.",
        "error",
      );
    }
    refreshButtons();
  })();
});

openOptionsButton.addEventListener("click", () => {
  void chrome.runtime.openOptionsPage();
});

async function init(): Promise<void> {
  addButton.disabled = true;
  roadmapButton.disabled = true;
  settings = await loadSettings();
  try {
    normalizeBaseUrl(settings.apiBaseUrl);
  } catch {
    setStatus("Configure a valid GraphMind base URL in Settings.", "error");
    return;
  }
  await refreshAuthStatus();
  await Promise.all([populateWorkspaces(), loadCurrentPage()]);
}

void init();
