import { GraphMindApiError, listWorkspaces } from "./api";
import { hasGraphMindSession } from "./session";
import {
  DEFAULT_BASE_URL,
  loadSettings,
  hostPermissionPattern,
  normalizeBaseUrl,
  saveSettings,
  type ExtensionSettings,
} from "./settings";

function byId<T extends HTMLElement>(id: string): T {
  const element = document.getElementById(id);
  if (!element) throw new Error(`Missing options element #${id}`);
  return element as T;
}

const form = byId<HTMLFormElement>("settings-form");
const baseUrlInput = byId<HTMLInputElement>("base-url");
const workspaceSelect = byId<HTMLSelectElement>("workspace-select");
const tokenInput = byId<HTMLInputElement>("api-token");
const clearTokenInput = byId<HTMLInputElement>("clear-token");
const statusEl = byId<HTMLParagraphElement>("status");
const testButton = byId<HTMLButtonElement>("test-connection");
const openGraphMindLink = byId<HTMLAnchorElement>("open-graphmind");
const backButton = byId<HTMLButtonElement>("back-to-clipper");

let savedSettings: ExtensionSettings;

function setStatus(message: string, tone: "neutral" | "success" | "error" = "neutral"): void {
  statusEl.textContent = message;
  statusEl.dataset.tone = tone === "neutral" ? "" : tone;
}

function formSettings(): ExtensionSettings {
  const base = normalizeBaseUrl(baseUrlInput.value);
  const typedToken = tokenInput.value.trim();
  const token = clearTokenInput.checked
    ? ""
    : typedToken || savedSettings.token;
  return {
    apiBaseUrl: base,
    workspaceId: workspaceSelect.value,
    token,
  };
}

async function refreshSessionHint(baseUrl: string, token: string): Promise<void> {
  if (token) return;
  const hasCookie = await hasGraphMindSession(baseUrl, {
    get: (details) => chrome.cookies.get(details),
  });
  if (hasCookie) {
    setStatus("A GraphMind browser session cookie was found for this origin.");
  }
}

function fillWorkspaceSelect(
  workspaces: Array<{ id: string; name: string }>,
  selectedId: string,
): void {
  workspaceSelect.replaceChildren(new Option("First workspace automatically", ""));
  for (const workspace of workspaces) {
    workspaceSelect.append(new Option(workspace.name, workspace.id));
  }
  if (selectedId && !workspaces.some((workspace) => workspace.id === selectedId)) {
    workspaceSelect.append(new Option(`Saved workspace (${selectedId})`, selectedId));
  }
  workspaceSelect.value = selectedId;
}

async function loadWorkspacesFor(settings: ExtensionSettings): Promise<void> {
  try {
    const workspaces = await listWorkspaces(settings);
    fillWorkspaceSelect(workspaces, settings.workspaceId);
  } catch {
    fillWorkspaceSelect([], settings.workspaceId);
  }
}

baseUrlInput.addEventListener("input", () => {
  try {
    openGraphMindLink.href = normalizeBaseUrl(baseUrlInput.value);
  } catch {
    openGraphMindLink.href = DEFAULT_BASE_URL;
  }
});

testButton.addEventListener("click", async () => {
  let settings: ExtensionSettings;
  try {
    settings = formSettings();
  } catch (error) {
    setStatus(error instanceof Error ? error.message : "Invalid base URL.", "error");
    return;
  }
  setStatus("Testing connection…");
  try {
    const workspaces = await listWorkspaces(settings);
    fillWorkspaceSelect(workspaces, settings.workspaceId);
    setStatus(
      `Connected. Found ${workspaces.length} workspace${workspaces.length === 1 ? "" : "s"}.`,
      "success",
    );
  } catch (error) {
    setStatus(
      error instanceof GraphMindApiError
        ? error.message
        : "Could not connect to GraphMind.",
      "error",
    );
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  let next: ExtensionSettings;
  try {
    next = formSettings();
  } catch (error) {
    setStatus(error instanceof Error ? error.message : "Invalid base URL.", "error");
    return;
  }

  try {
    const pattern = hostPermissionPattern(next.apiBaseUrl);
    if (chrome.permissions?.request) {
      const granted = await chrome.permissions.request({ origins: [pattern] });
      if (!granted) {
        setStatus(
          "Host permission was not granted. Allow access to this origin to use the clipper.",
          "error",
        );
        return;
      }
    }
  } catch {
    // Some browsers cannot prompt from this context; fetch may still work for
    // origins already covered by manifest host permissions.
  }

  try {
    savedSettings = await saveSettings(next);
    tokenInput.value = "";
    clearTokenInput.checked = false;
    baseUrlInput.value = savedSettings.apiBaseUrl;
    openGraphMindLink.href = savedSettings.apiBaseUrl;
    setStatus("Settings saved.", "success");
    await refreshSessionHint(savedSettings.apiBaseUrl, savedSettings.token);
    await loadWorkspacesFor(savedSettings);
  } catch (error) {
    setStatus(
      error instanceof Error ? error.message : "Could not save settings.",
      "error",
    );
  }
});

backButton.addEventListener("click", () => {
  window.close();
});

async function init(): Promise<void> {
  savedSettings = await loadSettings();
  baseUrlInput.value = savedSettings.apiBaseUrl;
  openGraphMindLink.href = savedSettings.apiBaseUrl;
  fillWorkspaceSelect([], savedSettings.workspaceId);
  if (savedSettings.token) {
    setStatus("An API token is saved. Leave the field blank to keep it.");
  } else {
    await refreshSessionHint(savedSettings.apiBaseUrl, "");
  }
  await loadWorkspacesFor(savedSettings);
}

void init();
